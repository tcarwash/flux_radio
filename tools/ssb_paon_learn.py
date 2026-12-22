#!/usr/bin/env python3
"""One learning step: measure the gate-bias error in a run and write the next command.

  ssb_paon_learn.py MOD.c IQ.cf32 NEXT.npz [--gain .6] [--apc-gain .4]

The PA loop is repeatable (about 1 dB run to run), so what is left after the matched
APC line can be predicted. Slow bias error goes to the APC target, the rest to the
driver code, and the remaining phase error to REG70.
"""
import argparse
from pathlib import Path

import numpy as np
from ssb_paon_gen import CHIPS, HIGH, target
from ssb_paon_identify import align, sent

import json
import mini_fmssb as mf

R = 32000


def measure(mod, iq):
    meta, seq, drv, apc, idx, q, t0 = align(mod, iq)
    chip = CHIPS[meta.get('chip', '4829')]        # b0: level of the top code at the matched bias, dB re Low
    was = np.load(Path(mod).with_suffix('.npz'))
    n, late, sl = len(seq), int(was['late']), chip['clock'] / meta['rate'] * R
    a = ((np.arange(n) - late) * sl).astype(int)
    p = np.r_[0, np.cumsum(abs(q) ** 2)]
    ok = (a >= 0) & (a + 9 < len(q))
    a = a.clip(0, len(q) - 10)
    got = 10 * np.log10((p[a + 9] - p[a]) / 9 + 1e-7)
    bias = got - np.array([dict((c[0], c[1]) for c in chip['codes'])[v] for v in drv]) - chip['b0']
    # phase left over at each phase-slot end, target removed, slow carrier drift removed
    g, h = mf.gain_table(json.loads(chip['cal'].read_text()))
    tx = 2 * np.pi * np.cumsum((np.interp(seq, g, h) - meta['dial'])[idx]) / R
    z = target(meta['sig'], meta['seconds'], meta['lo'], meta['hi'], meta['start'])
    z = z[np.minimum((np.arange(len(q)) / R / chip['clock'] * HIGH).astype(int), len(z) - 1)]
    e = q * np.exp(1j * tx) * np.conj(z)
    w = np.convolve(e, np.hanning(R // 10), 'same')
    e = e * np.exp(-1j * np.angle(w))
    c = np.r_[0, np.cumsum(e)]
    k = (np.arange(n + 1) * sl).astype(int)
    ph = np.angle(c[(k + 5).clip(0, len(q))] - c[(k - 5).clip(0, len(q))])
    return meta, was, drv, got, bias, ok & (got > -45), ph


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('mod')
    p.add_argument('iq')
    p.add_argument('next')
    p.add_argument('--gain', type=float, default=.6)
    p.add_argument('--apc-gain', type=float, default=.4, help='APC steps per dB')
    p.add_argument('--apc-lead', type=float, default=3.0, help='ms')
    p.add_argument('--phase-gain', type=float, default=.5)
    a = p.parse_args()
    meta, was, drv, got, bias, ok, ph = measure(a.mod, a.iq)
    B0 = CHIPS[meta.get('chip', '4829')]['b0']
    n, rate, env = len(drv), meta['rate'], was['env_db']
    w = np.hanning(int(.003 * rate) | 1)
    wt = ok * 10 ** (np.clip(got - B0, -30, 0) / 20)
    sm = np.convolve(bias.clip(-15, 15) * wt, w, 'same') / (np.convolve(wt, w, 'same') + .05)
    k = (2 * np.arange(n // 2) + 1 + int(a.apc_lead * rate / 1000)).clip(0, n - 1)
    apc = (was['apc'] - a.apc_gain * sm[k]).clip(0x38, 0x58)
    corr = was['level'] - env
    corr = np.where(ok, corr + a.gain * (-bias.clip(-15, 15) - corr), .5 * corr)
    late = int(was['late'])
    seen = np.r_[ok[late:], np.zeros(late + 1, bool)]
    # Wander slower than about 15 ms is carrier drift that differs every run: leave it alone.
    slow = np.convolve(np.exp(1j * ph) * seen, np.hanning(int(.03 * rate) | 1), 'same')
    ph = np.angle(np.exp(1j * ph) * np.conj(slow))
    phase = was['phase'] - a.phase_gain * np.where(seen, ph, 0)
    np.savez(a.next, level=(env + corr).clip(-33, 0), phase=phase, apc=apc)
    loud = ok & (env > -15)
    print('bias error rms %.1f dB (median %.1f), level error rms %.1f dB, phase error rms %.0f deg' % (
        np.sqrt(np.mean(bias[loud] ** 2)), np.median(bias[loud]), np.std((got - env)[loud]),
        np.degrees(np.sqrt(np.mean(ph[np.r_[loud[late:], np.zeros(late + 1, bool)]] ** 2)))))
