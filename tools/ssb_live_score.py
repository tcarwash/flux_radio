#!/usr/bin/env python3
"""Score live SSB recordings (ssb_live_bench.py) against the audio that was played.

  ssb_live_score.py --chip 4829 --audio speech.wav IQ.cf32 ... [--wav DIR]

The start time and the exact dial frequency are not known, so they are searched for. S/D
compares with ideal USB in 100 ms blocks, because the radio's gain control rides slowly, and
allows for the mic input's frequency response.
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import firwin, resample_poly

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import ssb_live_tables as tab                                        # noqa: E402
from ssb_paon_bench import FS as SDR_FS, HZ, LO                      # noqa: E402

R = 16000


def ideal(chip, wav):
    fs, x = wavfile.read(wav)
    x = resample_poly(x.astype(float), 5, 16)                        # 48 -> 15 kHz
    assert fs == 48000
    h = np.conj(tab.tables(chip)[0]['h'])
    return resample_poly(np.convolve(x, h)[:len(x)], 16, 15)


def baseband(path, near=60e3):
    """the recording at R, dial roughly at 0 Hz: the strongest signal within `near` of where the radio should be"""
    x = np.fromfile(path, np.complex64)
    x -= x.mean()
    n = 1 << 16
    p = sum(abs(np.fft.fft(x[i:i + n] * np.hanning(n))) ** 2 for i in range(0, len(x) - n, n))
    f = np.fft.fftfreq(n, 1 / SDR_FS)
    p[abs(f - (HZ - LO)) > near] = 0
    k = np.convolve(np.r_[p, p[:99]], np.ones(int(1500 * n / SDR_FS)), 'same')[:n]
    c = f[k.argmax()] - 1050
    x = x * np.exp(-2j * np.pi * c * np.arange(len(x)) / SDR_FS)
    g = np.gcd(R, int(SDR_FS))
    return resample_poly(x, R // g, int(SDR_FS) // g), c


def on_air(q):
    """samples between the start and the end of the transmission"""
    e = np.convolve(abs(q) ** 2, np.ones(400) / 400, 'same')
    k = np.flatnonzero(e > 20 * np.quantile(e, .1))
    return q[k[0]:k[-1]]


def align(q, z, first=0, last=None):
    """-> the ideal signal lined up with q (the player loops the WAV), frequency error, start"""
    m = R // 20
    n = len(q) // m * m
    tile = np.tile(z, 2 + n // len(z))
    best = (0,)
    for lag in range(first // 80 * 80, last or len(z), 8):                                 # half a millisecond at a time
        ref = tile[lag:lag + n].reshape(-1, m)
        if lag % 80 == 0 or best[0] and abs(lag - best[2]) < 160:
            # each 50 ms piece is allowed its own phase
            c = (abs(np.fft.fft(q[:n].reshape(-1, m) * ref.conj(), 4 * m)) ** 2).sum(0) / (abs(ref) ** 2).sum()
            c = np.r_[c[:m], c[-m:]]                                  # within +-R/4... of the rough dial
            k = c.argmax()
            if c[k] > best[0]:
                best = (c[k], (k if k < m else k - 2 * m) * R / (4 * m), lag)
    _, df, lag = best
    fine = lambda g, f: (abs((q[:n] * np.exp(-2j * np.pi * f * np.arange(n) / R) * tile[g:g + n].conj()                      # noqa: E731
                              ).reshape(-1, m).sum(1)) ** 2).sum()
    lag = max(range(max(lag - 80, first), min(lag + 80, last or len(z))), key=lambda g: fine(g, df))
    df = max(df + np.arange(-6, 6, .1), key=lambda f: fine(lag, f))
    return tile[lag:lag + len(q)], df, lag


def drift(q, ref):
    """dial frequency over the transmission: the parabola that lines up best over all 100 ms pieces
    together, so that a piece with little voice in it can't pull the fit away"""
    m, k = R // 10, 1 << 15
    F = np.fft.fftshift(np.fft.fftfreq(k, 1 / R))
    near = abs(F) < 100
    F, C, t = F[near], [], []
    for i in range(0, len(ref) - m, m):
        y, r = q[i:i + m] * np.hanning(m), ref[i:i + m]
        C.append((abs(np.fft.fftshift(np.fft.fft(y * r.conj(), k)))[near] ** 2) / (abs(y) ** 2).sum())
        t.append((i + m / 2) / len(q) * 2 - 1)
    C, t, at = np.array(C), np.array(t), np.arange(len(t))
    def fit(p):
        return C[at, np.clip(np.rint((np.polyval(p, t) - F[0]) / (F[1] - F[0])).astype(int), 0, len(F) - 1)].sum()
    best = max(((c, b, a) for c in range(-12, 13, 3) for b in range(-45, 46, 3) for a in range(-40, 41, 2)), key=fit)
    for step in (1, .3):
        g = np.arange(-3, 4) * step
        best = max(((best[0] + c, best[1] + b, best[2] + a) for c in g for b in g for a in g), key=fit)
    return np.polyval(best, np.arange(len(q)) / len(q) * 2 - 1), fit(best)


def equalise(q, z, taps=24, rounds=6):
    """The mic input's own frequency response (a gentle tilt) is not distortion: shape the ideal
    signal with the short filter that fits best, each 100 ms having its own gain and phase."""
    m = R // 10
    n = len(q) // m * m
    d = taps // 2
    A = np.stack([np.roll(z, i - d)[:n] for i in range(taps)], 1)
    w = np.zeros(taps, complex)
    w[d] = 1
    for _ in range(rounds):
        y = A @ w
        g = np.repeat([np.vdot(y[i:i + m], q[i:i + m]) / (np.vdot(y[i:i + m], y[i:i + m]).real + 1e-9)
                       for i in range(0, n, m)], m)
        B = A * g[:, None]
        G = B.conj().T @ B
        w = np.linalg.solve(G + np.eye(taps) * np.trace(G).real / taps * 1e-2, B.conj().T @ q[:n])
    return A @ w


def score(q, z, lo=250, hi=1850):
    m = R // 10
    n = len(q) // m * m
    q, z = q[:n], z[:n]
    e, sd = np.zeros(n, complex), []
    for i in range(0, n, m):
        s = slice(i, i + m)
        a = np.vdot(z[s], q[s]) / max(np.vdot(z[s], z[s]).real, 1e-9)
        e[s] = q[s] - a * z[s]
        sd.append(10 * np.log10(np.vdot(q[s], q[s]).real / np.vdot(e[s], e[s]).real))
    F, W = np.fft.fftfreq(n, 1 / R), np.hanning(n)
    pw = lambda v, a, b: (abs(np.fft.fft(v * W))[(F > a) & (F < b)] ** 2).sum()       # noqa: E731
    s = pw(q, lo, hi)
    return (10 * np.log10(s / pw(e, lo, hi)), 10 * np.log10(s / pw(q, -hi, -lo)),
            10 * np.log10(s / (pw(q, hi + 400, 6000) + pw(q, -6000, -hi - 400))), np.array(sd))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--chip', required=True)
    p.add_argument('--audio', required=True)
    p.add_argument('--wav', type=Path)
    p.add_argument('--start', type=float, nargs=2, default=(0, 0),
                   help='seconds: where to look for the start, for recordings too noisy to tell (see the others)')
    p.add_argument('iq', nargs='+', type=Path)
    a = p.parse_args()
    z = ideal(a.chip, a.audio)
    fir = firwin(401, [250, 1850], pass_zero=False, fs=R)
    for f in a.iq:
        q, c = baseband(f)
        q = on_air(q)
        q = q[R // 4:]                                                # past the unmodulated lead-in
        ref, df, lag = align(q, z, *(int(v * R) for v in a.start))
        q = q * np.exp(-2j * np.pi * df * np.arange(len(q)) / R)
        if a.start[1]:                                                # start and drift together
            tile = np.tile(z, 2 + len(q) // len(z))
            at = lambda g: drift(q, tile[g:g + len(q)])[1]            # noqa: E731
            lag = max(range(int(a.start[0] * R), int(a.start[1] * R), 8), key=at)
            lag = max(range(lag - 7, lag + 8, 2), key=at)
            ref = tile[lag:lag + len(q)]
        fd = drift(q, ref)[0]
        q = q * np.exp(-2j * np.pi * np.cumsum(fd) / R)
        raw = score(q, ref)[0]
        ref = equalise(q, ref)
        sd, opp, far, blocks = score(q[:len(ref)], ref)
        print(f'{f.stem}: {len(q) / R:.2f} s, dial {c + df + LO - HZ:+.1f} Hz drifting {fd[-1] - fd[0]:+.0f} Hz, start {lag / R:.3f} s, S/D {sd:.1f} dB ({raw:.1f} without the mic response), opposite sideband '
              f'{opp:.1f} dB, outside +-1.85 kHz {far:.1f} dB, 100 ms blocks {np.round(blocks).astype(int).tolist()}')
        if a.wav:
            y = np.convolve(q.real, fir, 'same')
            wavfile.write(a.wav / f'{f.stem}.wav', R, (y / abs(y).max() * 26000).astype(np.int16))


if __name__ == '__main__':
    main()
