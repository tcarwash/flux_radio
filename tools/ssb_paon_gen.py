#!/usr/bin/env python3
"""Make PA-on polar SSB test modules, and score a capture against the target.

  ssb_paon_gen.py make OUT.c --sig eq|tt35|tone|speech [--codes TABLE.json] ...
  ssb_paon_gen.py score OUT.c CAPTURE.cf32

A code table is a list of [reg36, level_dB, phase_deg]; levels are the fast
(sub-ms) response at a steady gate bias, measured with ssb_paon_pulse_analysis.py.
"""
import argparse
import json
import sys
from math import gcd
from pathlib import Path

import numpy as np
from scipy.signal import hilbert, resample_poly

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'tools/upstream_ssb')]
import mini_fmssb as mf                                            # noqa: E402

CAL = ROOT / 'tools/upstream_ssb/data/k6b_fskhold_coarse.json'
SPEECH = ROOT / 'sotto/codec/codec2/raw/hts1a.raw'
HIGH, CLOCK = 16000, 1.00203725
# Driver codes with the APC target fixed: fast response measured on the bench K6 at APC 0x4A.
FAST = [(0xa2, 0, 0), (0x9a, -1.9, -2), (0x98, -4.4, -8), (0x92, -6.5, -14), (0x91, -7.5, -15),
        (0x90, -8.1, -20), (0x8a, -11.2, -33), (0x89, -13.0, -43), (0x88, -14.2, -52), (0x82, -25.5, -90),
        (0x80, -28.0, -85)]


def target(sig, seconds, lo, hi, start=0.0):
    """analytic target at 16 kHz, peak 1"""
    n = int(seconds * HIGH)
    t = np.arange(n) / HIGH
    if sig == 'speech':
        x = np.fromfile(SPEECH, np.int16).astype(float)[int(start * 8000):][:int(seconds * 8000) + 400]
        x = resample_poly(x, 2, 1)
        X = np.fft.fft(hilbert(x))
        f = np.fft.fftfreq(len(x), 1 / HIGH)
        edge = lambda a, w: np.clip((a / w + 1) / 2, 0, 1)            # noqa: E731
        z = np.fft.ifft(X * edge(f - lo, 40) * edge(hi - f, 60))[:n]
        lv = np.quantile(abs(z), .97)
        return z / np.maximum(abs(z), lv)                             # clip the top 3 %
    if sig == 'tone':
        return np.exp(2j * np.pi * 1000 * t)
    k = {'eq': 1.0, 'tt35': .35}[sig]
    return (np.exp(2j * np.pi * 800 * t) + k * np.exp(2j * np.pi * 1300 * t)) / (1 + k)


def make(a):
    codes = json.loads(Path(a.codes).read_text()) if a.codes else FAST
    if a.phase_only:
        codes = codes[:1]
    rate = 10000 // a.slot
    z = target(a.sig, a.seconds, a.lo, a.hi, a.start)
    n = int(a.seconds * rate) & ~15
    env_db = 20 * np.log10(np.maximum(abs(z[((np.arange(n) + .5) * HIGH / rate).astype(int)]), 1e-4))
    lv = np.array([c[1] for c in codes])
    fix = np.load(a.learned) if a.learned else dict(level=env_db + a.trim, phase=np.zeros(n))
    am = np.abs(fix['level'][:, None] - lv[None]).argmin(1)
    # APC target every 2 slots: the envelope, smoothed and moved earlier by the loop's lag, sets
    # it between --apc-lo (silence) and --apc, so the loop never sees a drive-made current drop.
    e = np.convolve(abs(z), np.hanning(int(a.smooth * HIGH / 500) | 1), 'same') / np.hanning(int(a.smooth * HIGH / 500) | 1).sum()
    e = e[np.clip(((np.arange(n // 2) + 1) * 2 * HIGH / rate + a.apc_lead * HIGH / 1000).astype(int), 0, len(e) - 1)]
    lo_t = a.apc if a.apc_lo is None else a.apc_lo
    tgt = lo_t + (a.apc - lo_t) * np.minimum(e / a.apc_ref, 1) ** a.apc_exp
    apcs = np.unique(np.round(np.linspace(lo_t, a.apc, 16)).astype(int))
    ap = np.abs(tgt[:, None] - apcs[None]).argmin(1)
    word = lambda v: [hex(sum(int(q) << 4 * k for k, q in enumerate(v[i:i + 8]))) for i in range(0, len(v), 8)]  # noqa: E731
    # Phase target at slot ends, less the phase each amplitude code adds.
    b = np.minimum((np.arange(n + 1) * HIGH / rate).astype(int), len(z) - 1)
    un = np.unwrap(np.angle(z))[b]
    pm = np.radians(np.array([c[2] for c in codes]))[am]
    ph = un - (np.r_[pm, pm[-1]] if a.pm else 0) + np.r_[fix['phase'], fix['phase'][-1]]
    g, h = mf.gain_table(json.loads(CAL.read_text()))
    seq = mf.track_phase(ph, np.zeros(n, bool), rate / CLOCK, a.dial, g, h)
    rows = lambda v: ',\n '.join(','.join(map(str, v[i:i + 25])) for i in range(0, len(v), 25))  # noqa: E731
    meta = dict(sig=a.sig, seconds=a.seconds, lo=a.lo, hi=a.hi, start=a.start, rate=rate, dial=a.dial)
    Path(a.out).write_text(
        f'// {json.dumps(meta)}\n#define SP_N {n}u\n#define SP_SLOT_TICKS {a.slot}u\n'
        f'#define SP_LEAD_TICKS {a.lead}u\n#define SP_LEASE {int(a.seconds * 1000) + 450}u\n'
        f'#define SP_REST 0x{(apcs[ap[0]] << 8) | codes[am[0]][0]:04x}u\n#include <stdint.h>\n'
        f'static const uint8_t sp_drv[]={{{",".join(hex(c[0]) for c in codes)}}},sp_apc[]={{{",".join(map(str, apcs))}}};\n'
        f'static const uint8_t sp_ph[SP_N]={{\n {rows(seq)}}};\n'
        f'static const uint32_t sp_am[]={{\n {rows(word(am))}}},sp_ap[]={{\n {rows(word(ap))}}};\n'
        f'#include "{ROOT}/c/k6/mod/ssb_polar_paon.h"\n')
    # What perfect actuators would send: the ceiling set by slot rate and code steps.
    f = np.repeat(np.interp(seq, g, h) - a.dial, 8)
    p = 2 * np.pi * (np.cumsum(f) - f / 2) * CLOCK / (8 * rate) + ph[0] + np.repeat(pm, 8)
    q = 10 ** (np.repeat(lv[am], 8) / 20) * np.exp(1j * p)
    x = z[np.minimum(((np.arange(8 * n) + .5) * HIGH / (8 * rate)).astype(int), len(z) - 1)]
    W, F = np.hanning(8 * n), np.fft.fftfreq(8 * n, 1 / (8 * rate))
    k = (F > a.lo - 50) & (F < a.hi + 50)
    e = q - np.vdot(x, q) / np.vdot(x, x) * x
    pw = lambda v, m: (abs(np.fft.fft(v * W))[m] ** 2).sum()           # noqa: E731
    print(a.out.split('/')[-1], n, 'slots, codes', np.bincount(am, minlength=len(codes)).tolist(),
          'ideal S/D %.1f dB, opposite %.1f dB' % (10 * np.log10(pw(q, k) / pw(e, k)),
                                                   10 * np.log10(pw(q, k) / pw(q, (F > -a.hi) & (F < -a.lo)))))


def score(a):
    from ssb_paon_ladder_analysis import FS, load
    meta = json.loads(open(a.mod).readline()[3:])
    y, on, df, r, noise = load(a.iq, 32000)
    y = y * np.exp(-2j * np.pi * meta['dial'] * np.arange(len(y)) / r)
    x = resample_poly(target(meta['sig'], meta['seconds'], meta['lo'], meta['hi'], meta['start']), 2, 1)
    x = np.interp(np.arange(int(len(x) * CLOCK)) / CLOCK, np.arange(len(x)), x.real) + \
        1j * np.interp(np.arange(int(len(x) * CLOCK)) / CLOCK, np.arange(len(x)), x.imag)
    # Fit start time and offset on energy-weighted 100 ms blocks, then follow slow carrier drift.
    d, m = 4, 800
    yy, xx = resample_poly(y[on:on + r * 2 // 5 + len(x)], 1, d), resample_poly(x, 1, d)
    best = (0, 0, 0)
    for f0 in np.arange(-60, 61, 4.0):
        w = yy * np.exp(-2j * np.pi * f0 * np.arange(len(yy)) * d / r)
        acc = 0
        for i in range(0, len(xx) - m, m):
            acc = acc + abs(np.fft.ifft(np.fft.fft(w[i:], 1 << 14) * np.conj(np.fft.fft(xx[i:i + m], 1 << 14)))[:r * 2 // 5 // d])
        if acc.max() > best[0]:
            best = (acc.max(), int(acc.argmax()) * d, f0)
    _, k, f0 = best
    q = y[on + k:on + k + len(x)] * np.exp(-2j * np.pi * f0 * np.arange(len(x)) / r)
    x = x[:len(q)]
    B = r // 25
    v = np.array([np.vdot(x[i:i + B], q[i:i + B]) for i in range(0, len(q) - B + 1, B)])
    p = np.array([np.vdot(x[i:i + B], x[i:i + B]).real for i in range(0, len(q) - B + 1, B)])
    ker = np.array([.5, 1, .5])
    ph = np.unwrap(np.angle(np.convolve(v, ker, 'same')))
    gains = (v / np.maximum(p, 1e-9))[p > .05 * p.max()]
    q = q * np.exp(-1j * np.interp(np.arange(len(q)), (np.arange(len(v)) + .5) * B, ph))
    n = len(v) * B
    q, x = q[:n], x[:n]
    g = np.vdot(x, q) / np.vdot(x, x)
    F = np.fft.fftfreq(n, 1 / r)
    W = np.hanning(n)
    Q, E = abs(np.fft.fft(q * W)) ** 2, abs(np.fft.fft((q - g * x) * W)) ** 2
    band = lambda P, l, h: P[(F >= l) & (F <= h)].sum()                # noqa: E731
    lo, hi = meta['lo'], meta['hi']
    S = band(Q, lo - 50, hi + 50)
    db = lambda v: round(float(10 * np.log10(v)), 1)                    # noqa: E731
    ref = np.sqrt(np.mean(abs(y[on + r // 100:on + r // 28]) ** 2))
    print(Path(a.iq).name, 'start %.1f ms, offset %+.0f Hz' % (k * 1e3 / r, f0), dict(
        rms_vs_carrier_db=db(np.mean(abs(q) ** 2) / ref ** 2), peak_vs_carrier_db=db(np.quantile(abs(q), .99) ** 2 / ref ** 2),
        inband_signal_to_distortion_db=db(S / band(E, lo - 50, hi + 50)),
        opposite_sideband_db=db(S / band(Q, -hi, -lo)), below_3k_other_db=db(S / (band(Q, -3000, lo - 50) + band(Q, hi + 50, 3000))),
        adjacent_3_8k_db=db(S / (band(Q, 3000, 8000) + band(Q, -8000, -3000))),
        envelope_corr=round(float(np.corrcoef(abs(np.convolve(q, np.ones(32) / 32, 'same')), abs(x))[0, 1]), 3),
        block_gain_spread_db=[round(float(v), 1) for v in 20 * np.log10(np.quantile(abs(gains) / abs(g), [.1, .5, .9]))]))
    if meta['sig'] in ('eq', 'tt35'):
        f = lambda v: abs(np.vdot(np.exp(2j * np.pi * v / CLOCK * np.arange(n) / r) * W, q)) ** 2   # noqa: E731
        p = f(800)
        print('  dBc re 800 Hz:', {v: db(f(v) / p) for v in (-1200, -700, -200, 300, 800, 1300, 1800, 2300, 2800, 3300)})
    if a.wav:
        import wave
        o = resample_poly(np.real(q), 1, 4)
        o = (o / abs(o).max() * 28000).astype(np.int16)
        with wave.open(a.wav, 'wb') as fh:
            fh.setnchannels(1), fh.setsampwidth(2), fh.setframerate(r // 4), fh.writeframes(o.tobytes())


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    s = p.add_subparsers(dest='cmd', required=True)
    m = s.add_parser('make')
    m.add_argument('out')
    m.add_argument('--sig', choices=('eq', 'tt35', 'tone', 'speech'), required=True)
    m.add_argument('--codes')
    m.add_argument('--apc', type=lambda v: int(v, 0), default=0x4a)
    m.add_argument('--apc-lo', type=lambda v: int(v, 0))
    m.add_argument('--apc-lead', type=float, default=3.0, help='ms')
    m.add_argument('--apc-exp', type=float, default=1.0)
    m.add_argument('--apc-ref', type=float, default=.6, help='smoothed envelope that gets the full --apc')
    m.add_argument('--smooth', type=float, default=2.0, help='ms, half width')
    m.add_argument('--seconds', type=float, default=1.0)
    m.add_argument('--start', type=float, default=0.0)
    m.add_argument('--lo', type=float, default=300)
    m.add_argument('--hi', type=float, default=1600)
    m.add_argument('--dial', type=float, default=600)
    m.add_argument('--slot', type=int, default=5)
    m.add_argument('--lead', type=int, default=2)
    m.add_argument('--trim', type=float, default=0.0, help='dB, headroom for learned corrections')
    m.add_argument('--learned', help='npz from ssb_paon_learn.py')
    m.add_argument('--phase-only', action='store_true')
    m.add_argument('--no-pm', dest='pm', action='store_false')
    c = s.add_parser('score')
    c.add_argument('mod')
    c.add_argument('iq')
    c.add_argument('--wav')
    a = p.parse_args()
    (make if a.cmd == 'make' else score)(a)
