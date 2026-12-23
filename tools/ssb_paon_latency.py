#!/usr/bin/env python3
"""How much earlier REG36 reaches the air than REG70, from a speech run: ssb_paon_latency.py MOD.c IQ.cf32"""
import sys

import numpy as np
from ssb_paon_gen import CHIPS
from ssb_paon_identify import align

meta, seq, drv, apc, idx, q, t0 = align(*sys.argv[1:3])
lv = dict((c[0], c[1]) for c in CHIPS[meta.get('chip', '4829')]['codes'])
x = np.array([lv[v] for v in drv])
sl = CHIPS[meta.get('chip', '4829')]['clock'] / meta['rate'] * 32000
p = np.r_[0, np.cumsum(abs(q) ** 2)]
use = np.flatnonzero((abs(np.diff(x)) > 2) & (x[1:] > -22) & (x[:-1] > -22)) + 1
r = []
for o in np.arange(-10, 3, .125):
    a = ((np.arange(len(x)) + o) * sl).astype(int).clip(0, len(q) - 5)
    v = 10 * np.log10((p[a + 4] - p[a]) / 4 + 1e-7)
    r.append((np.corrcoef(v[use] - v[use - 1], x[use] - x[use - 1])[0, 1], -o * 1000 / meta['rate']))
print(sys.argv[2].split('/')[-1], ' '.join('%.2f ms (%.2f)' % (m, c) for c, m in sorted(r, reverse=True)[:5]))
