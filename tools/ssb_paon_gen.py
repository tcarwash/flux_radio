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
FAST = [(0xa2, 0, 0), (0x9a, -1.6, -1), (0x98, -3.5, -6), (0x92, -6.1, -13), (0x91, -7.2, -15), (0x90, -8.4, -17),
        (0x8a, -12, -34), (0x89, -12.8, -32), (0x88, -15, -46), (0x82, -27.5, -114), (0x81, -30.3, -117), (0x80, -33, -121)]
# APC target that leaves the gate bias where it is at each output level (dB re code 0xa2). With
# drive and target moved together along this line the PA-current loop sees no error to correct.
MATCH = [(-60, 60), (-27.5, 60), (-15.2, 62.5), (-12.5, 63.5), (-8.4, 67), (-7.2, 68.5), (-6.1, 70), (-3.5, 72.5), (-1.6, 75.5), (0, 79)]

# The Orange (0x4819), PA-on driver codes measured from a -23 dB steady carrier; 0 dB is 0xd7.
ORANGE = [(0xd7, 0, 0), (0xd6, -3.4, 0), (0xd5, -7.2, 1), (0xcf, -9, 9), (0xd4, -11.6, -3), (0xce, -13.9, 1), (0xcd, -19.5, -29),
          (0xd3, -20.9, -31), (0xcc, -23.8, -61), (0xd2, -27, -85), (0xd1, -33.7, -133), (0xc8, -41, -140)]
# still: settled points of the PA loop, (APC target, output level, gate bias), dB re the top code
CHIPS = {'4829': dict(codes=FAST, b0=-18.4, cal=CAL, low=0xb4a2, off=0x22, clock=CLOCK,
                     still=[(0x3a, -18.4, -10), (0x3e, -16.1, -7.7), (0x42, -12, -12), (0x46, -6.6, -6.6), (0x46, -6.6, -.5), (0x4a, -3.3, -3.3)]),
         '4819': dict(codes=ORANGE, b0=-13.8, cal=CAL.with_name('fd6818_fskhold_coarse.json'), low=0xaad7, off=0x7f, clock=1.0002,
                     still=[(0x38, -23.7, -23.7), (0x3c, -18.2, -18.2), (0x40, -11.7, -11.7), (0x42, -9.3, 2.3), (0x42, -9.1, -.1),
                            (0x44, -6.9, -6.9)])}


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


def plan(m, want, bias, lv, dt, a):
    """Drive levels and APC targets that put `want` (dB re code 0xa2) on the air through the PA loop.

    The APC target is what the loop model needs to stay at `bias`, with its filter lag undone.
    Then the model runs forward one slot at a time and each driver code makes up for the gate
    bias it predicts. Needs only a few ms of look-ahead, so it could run on live audio.
    """
    from ssb_paon_model import KNOTS
    knots = np.array([m['m%d' % i] for i in range(len(KNOTS))])
    n = len(want)
    s = np.interp(want.clip(lv[-1] + bias, None), KNOTS, knots) + m['kb'] * bias
    w = np.hanning(int(2 * a.smooth / dt) | 1)
    s = np.convolve(np.pad(s, len(w) // 2, 'edge'), w / w.sum(), 'valid')[:n]
    s = s + a.emph * m['ts'] * np.gradient(s, dt)
    k = (np.arange(0, n, 2) + .5 + a.plan_lead / dt).round().astype(int).clip(0, n - 1)
    apc = s[k].clip(0x36, a.apc_max)
    level, f, b, h = np.zeros(n), apc[0], bias, dt / 2
    for i in range(n):
        level[i] = lv[np.abs(want[i] - b - lv).argmin()]
        for _ in range(2):
            f += (apc[i // 2] - f) * (1 - np.exp(-h / m['ts']))
            e = f - np.interp(level[i] + b, KNOTS, knots) - m['kb'] * b
            b = float(np.clip(b + h * m['gup' if e > 0 else 'gdn'] * e, -25, 22))
    return dict(level=level, phase=np.zeros(n + 1)), apc


def make(a):
    chip = CHIPS[a.chip]
    ck = chip['clock']                                  # tick stretch, measured per radio
    codes = json.loads(Path(a.codes).read_text()) if a.codes else chip['codes']
    if a.phase_only:
        codes = codes[:1]
    rate = 10000 // a.slot
    z = target(a.sig, a.seconds, a.lo, a.hi, a.start)
    n = int(a.seconds * rate) & ~15
    env_db = 20 * np.log10(np.maximum(abs(z[((np.arange(n) + .5) * HIGH / rate).astype(int)]), 1e-4))
    # REG70 reaches the air about 2 ms after REG36, so each amplitude goes out that much later.
    late = int(round(a.am_delay * rate / 1000))
    env_db = np.r_[np.full(late, env_db[0]), env_db[:n - late]]
    lv = np.array([c[1] for c in codes])
    fix = np.load(a.learned) if a.learned else dict(level=env_db + a.trim, phase=np.zeros(n + 1))
    am = np.abs(fix['level'][:, None] - lv[None]).argmin(1)
    # APC target every 2 slots: the envelope, smoothed and moved earlier by the loop's lag, sets
    # it between --apc-lo (silence) and --apc, so the loop never sees a drive-made current drop.
    e = np.convolve(abs(z), np.hanning(int(a.smooth * HIGH / 500) | 1), 'same') / np.hanning(int(a.smooth * HIGH / 500) | 1).sum()
    e = e[np.clip(((np.arange(n // 2) + 1) * 2 * HIGH / rate + a.apc_lead * HIGH / 1000).astype(int), 0, len(e) - 1)]
    lo_t = a.apc if a.apc_lo is None else a.apc_lo
    tgt = lo_t + (a.apc - lo_t) * np.minimum(e / a.apc_ref, 1) ** a.apc_exp
    if a.match:
        w = np.hanning(int(a.smooth * HIGH / 500) | 1)
        e = np.interp(20 * np.log10(np.maximum(abs(z), 1e-4)) + a.trim, *np.array(MATCH).T) + a.match_shift
        k = np.clip(((np.arange(n // 2) + .5) * 2 * HIGH / rate + (a.apc_lead - a.am_delay) * HIGH / 1000).astype(int), 0, len(e) - 1)
        tgt = np.convolve(np.pad(e, len(w) // 2, 'edge'), w / w.sum(), 'valid')[k]
        lo_t, a.apc = tgt.min(), tgt.max()
    if a.plan:
        fix, tgt = plan(json.loads(Path(a.plan).read_text()), env_db + a.trim + a.bias, a.bias, lv, 1000 / rate, a)
        lo_t, a.apc = np.quantile(tgt, [.01, .99])
        am = np.abs(fix['level'][:, None] - lv[None]).argmin(1)
        pm = np.radians(np.array([c[2] for c in codes]))[am]
    if a.learned:
        tgt = fix['apc']
        lo_t, a.apc = np.quantile(tgt, [.002, .998])
    apcs = np.unique(np.round(np.linspace(lo_t, a.apc, 16)).astype(int))
    # The target's path is slow, so carry each rounding error into the next slot pair.
    ap, err = np.zeros(n // 2, int), 0.0
    for i in range(n // 2):
        ap[i] = np.abs(tgt[i] + err - apcs).argmin()
        err = float(np.clip(err + tgt[i] - apcs[ap[i]], -2, 2))
    np.savez(Path(a.out).with_suffix('.npz'), level=fix['level'], phase=fix['phase'], apc=tgt, env_db=env_db, late=late)
    word = lambda v: [hex(sum(int(q) << 4 * k for k, q in enumerate(v[i:i + 8]))) for i in range(0, len(v), 8)]  # noqa: E731
    # Phase target at slot ends, less the phase each amplitude code adds.
    b = np.minimum((np.arange(n + 1) * HIGH / rate).astype(int), len(z) - 1)
    un = np.unwrap(np.angle(z))[b]
    pm = np.radians(np.array([c[2] for c in codes]))[am]
    pm = np.r_[pm[late:], np.full(late, pm[-1])]
    ph = un - (np.r_[pm, pm[-1]] if a.pm else 0) + fix['phase']
    g, h = mf.gain_table(json.loads(chip['cal'].read_text()))
    seq = mf.track_phase(ph, np.zeros(n, bool), rate / ck, a.dial, g, h)
    rows = lambda v: ',\n '.join(','.join(map(str, v[i:i + 25])) for i in range(0, len(v), 25))  # noqa: E731
    meta = dict(sig=a.sig, seconds=a.seconds, lo=a.lo, hi=a.hi, start=a.start, rate=rate, dial=a.dial, chip=a.chip)
    Path(a.out).write_text(
        f'// {json.dumps(meta)}\n#define SP_N {n}u\n#define SP_SLOT_TICKS {a.slot}u\n'
        f'#define SP_LEAD_TICKS {a.lead}u\n#define SP_LEASE {int(a.seconds * 1000) + 450}u\n'
        f'#define SP_CHIP 0x{a.chip}u\n#define SP_OFF {chip["off"]:#x}u\n'
        f'#define SP_REST 0x{(apcs[ap[0]] << 8) | codes[am[0]][0]:04x}u\n#include <stdint.h>\n'
        f'static const uint8_t sp_drv[]={{{",".join(hex(c[0]) for c in codes)}}},sp_apc[]={{{",".join(map(str, apcs))}}};\n'
        f'static const uint8_t sp_ph[SP_N]={{\n {rows(seq)}}};\n'
        f'static const uint32_t sp_am[]={{\n {rows(word(am))}}},sp_ap[]={{\n {rows(word(ap))}}};\n'
        f'#include "{ROOT}/c/k6/mod/ssb_polar_paon.h"\n')
    # What perfect actuators would send: the ceiling set by slot rate and code steps.
    f = np.repeat(np.interp(seq, g, h) - a.dial, 8)
    p = 2 * np.pi * (np.cumsum(f) - f / 2) * ck / (8 * rate) + ph[0] + np.repeat(pm, 8)
    q = 10 ** (np.repeat(np.r_[lv[am][late:], np.full(late, lv[-1])], 8) / 20) * np.exp(1j * p)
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
    ck = CHIPS[meta.get('chip', '4829')]['clock']
    y, on, df, r, noise = load(a.iq, 32000)
    y = y * np.exp(-2j * np.pi * meta['dial'] * np.arange(len(y)) / r)
    x = resample_poly(target(meta['sig'], meta['seconds'], meta['lo'], meta['hi'], meta['start']), 2, 1)
    x = np.interp(np.arange(int(len(x) * ck)) / ck, np.arange(len(x)), x.real) + \
        1j * np.interp(np.arange(int(len(x) * ck)) / ck, np.arange(len(x)), x.imag)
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
    raw = q
    def follow(q, B):
        """Take out carrier phase wander slower than about 2 B, weighted by energy; -> q, block gains."""
        v = np.array([np.vdot(x[i:i + B], q[i:i + B]) for i in range(0, len(q) - B + 1, B)])
        p = np.array([np.vdot(x[i:i + B], x[i:i + B]).real for i in range(0, len(q) - B + 1, B)])
        ph = np.unwrap(np.angle(np.convolve(v, np.array([.5, 1, .5]), 'same')))
        gains = (v / np.maximum(p, 1e-9))[p > .05 * p.max()]
        return q * np.exp(-1j * np.interp(np.arange(len(q)), (np.arange(len(v)) + .5) * B, ph)), gains
    B = r // 25
    q, gains = follow(raw, B)
    n = len(q) // B * B
    q, x = q[:n], x[:n]
    g = np.vdot(x, q) / np.vdot(x, x)
    F = np.fft.fftfreq(n, 1 / r)
    W = np.hanning(n)
    Q, E = abs(np.fft.fft(q * W)) ** 2, abs(np.fft.fft((q - g * x) * W)) ** 2
    band = lambda P, l, h: P[(F >= l) & (F <= h)].sum()                # noqa: E731
    lo, hi = meta['lo'], meta['hi']
    S = band(Q, lo - 50, hi + 50)
    q10 = follow(raw[:n], r // 100)[0]
    e10 = q10 - np.vdot(x, q10) / np.vdot(x, x) * x
    S10, E10 = abs(np.fft.fft(q10 * W)) ** 2, abs(np.fft.fft(e10 * W)) ** 2
    db = lambda v: round(float(10 * np.log10(v)), 1)                    # noqa: E731
    ref = np.sqrt(np.mean(abs(y[on + r // 100:on + r // 28]) ** 2))
    print(Path(a.iq).name, 'start %.1f ms, offset %+.0f Hz' % (k * 1e3 / r, f0), dict(
        rms_vs_carrier_db=db(np.mean(abs(q) ** 2) / ref ** 2), peak_vs_carrier_db=db(np.quantile(abs(q), .99) ** 2 / ref ** 2),
        inband_signal_to_distortion_db=db(S / band(E, lo - 50, hi + 50)),
        signal_to_distortion_10ms_drift_removed_db=db(band(S10, lo - 50, hi + 50) / band(E10, lo - 50, hi + 50)),
        opposite_sideband_db=db(S / band(Q, -hi, -lo)), below_3k_other_db=db(S / (band(Q, -3000, lo - 50) + band(Q, hi + 50, 3000))),
        adjacent_3_8k_db=db(S / (band(Q, 3000, 8000) + band(Q, -8000, -3000))),
        envelope_corr=round(float(np.corrcoef(abs(np.convolve(q, np.ones(32) / 32, 'same')), abs(x))[0, 1]), 3),
        block_gain_spread_db=[round(float(v), 1) for v in 20 * np.log10(np.quantile(abs(gains) / abs(g), [.1, .5, .9]))]))
    if meta['sig'] in ('eq', 'tt35'):
        f = lambda v: abs(np.vdot(np.exp(2j * np.pi * v / ck * np.arange(n) / r) * W, q)) ** 2   # noqa: E731
        p = f(800)
        print('  dBc re 800 Hz:', {v: db(f(v) / p) for v in (-1200, -700, -200, 300, 800, 1300, 1800, 2300, 2800, 3300)})
    if a.wav:
        import wave
        o = resample_poly(np.real(raw), 1, 4)             # as an SSB receiver hears it, tuned once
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
    m.add_argument('--chip', choices=('4829', '4819'), default='4829')
    m.add_argument('--apc', type=lambda v: int(v, 0), default=0x4a)
    m.add_argument('--apc-lo', type=lambda v: int(v, 0))
    m.add_argument('--apc-lead', type=float, default=3.0, help='ms')
    m.add_argument('--plan', help='loop model from ssb_paon_model.py')
    m.add_argument('--bias', type=float, default=0.0, help='gate bias to hold, dB')
    m.add_argument('--emph', type=float, default=1.0, help='how much of the APC filter lag to undo')
    m.add_argument('--plan-lead', type=float, default=0.0, help='ms')
    m.add_argument('--apc-max', type=float, default=0x58)
    m.add_argument('--match', action='store_true', help='APC target follows the constant-bias line')
    m.add_argument('--match-shift', type=float, default=0.0)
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
    m.add_argument('--am-delay', type=float, default=2.0, help='ms')
    m.add_argument('--phase-only', action='store_true')
    m.add_argument('--no-pm', dest='pm', action='store_false')
    c = s.add_parser('score')
    c.add_argument('mod')
    c.add_argument('iq')
    c.add_argument('--wav')
    a = p.parse_args()
    (make if a.cmd == 'make' else score)(a)
