#!/usr/bin/env python3
"""One iterative-learning step: compare a run with its target and write the next command.

  ssb_paon_learn.py MOD.c IQ.cf32 PREV.npz|- NEXT.npz [--gain .6] [--peak -28]
"""
import argparse

import numpy as np
from ssb_paon_gen import CLOCK, HIGH, target
from ssb_paon_identify import align

p = argparse.ArgumentParser()
p.add_argument('mod')
p.add_argument('iq')
p.add_argument('prev')
p.add_argument('next')
p.add_argument('--gain', type=float, default=.6)
p.add_argument('--peak', type=float, default=-28.0, help='target peak, dB re the low-power carrier')
p.add_argument('--trim', type=float, default=-4.0)
a = p.parse_args()
meta, seq, drv, apc, idx, q, t0 = align(a.mod, a.iq)
n, rate = len(seq), meta['rate']
z = target(meta['sig'], meta['seconds'], meta['lo'], meta['hi'], meta['start'])
x = z[((np.arange(n) + .5) * HIGH / rate).astype(int)]
want = 20 * np.log10(np.maximum(abs(x), 1e-4))
prev = dict(level=want + a.trim, phase=np.zeros(n)) if a.prev == '-' else dict(np.load(a.prev))
fr = (np.arange(len(idx)) / 32000 / (CLOCK / rate)) % 1
s, c = np.zeros(n, complex), np.zeros(n)
# Remove the target phase instead of the sent one, so table and learned phases are both judged.
xf = z[np.minimum((np.arange(len(idx)) / 32000 / CLOCK * HIGH).astype(int), len(z) - 1)]
np.add.at(s, idx[fr > .4], q[fr > .4])
np.add.at(c, idx[fr > .4], 1)
s /= np.maximum(c, 1)
got = 20 * np.log10(abs(s) + 1e-4)
err = a.peak + want - got
loud = want > -20
# Quiet slots: stay at the floor rather than chase the receiver noise.
step = np.where(loud, np.clip(a.gain * err, -4, 4), np.clip(a.gain * np.minimum(err, 0), -4, 0))
np.savez(a.next, level=np.clip(prev['level'] + step, -32, 1), phase=prev['phase'])
print('loud slots: level error rms %.2f dB, median %.2f; at top code %.0f %%' % (
    np.sqrt(np.mean(err[loud] ** 2)), np.median(err[loud]), 100 * np.mean(drv[loud] == 0xa2)))
