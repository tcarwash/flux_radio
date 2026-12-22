#!/usr/bin/env python3
"""Level (dB re Low) in 0.5 ms bins after each step of a ladder run, with the base level before it."""
import sys

import numpy as np
from ssb_paon_ladder_analysis import CLOCK, T0, load

steps = eval('[' + open(sys.argv[2]).read().split('\n')[0].split(' ', 2)[2].replace('{', '(').replace('}', ')') + ']')
y, on, df, rate, noise = load(sys.argv[1])
ref = np.sqrt(np.mean(abs(y[on + rate // 100:on + rate // 28]) ** 2))
print('noise %.1f dB' % (20 * np.log10(noise / ref)))
q, t = rate // 2000, on / rate + T0 - .002
for i, (code, ticks) in enumerate(steps):
    d = ticks * 1e-4 * CLOCK
    if i & 1:
        a = int(t * rate)
        lv = lambda v: 20 * np.log10(np.sqrt(np.mean(abs(v) ** 2)) / ref + 1e-6)    # noqa: E731
        b = [lv(y[a + k * q:a + (k + 1) * q]) for k in range(-3, int(d * rate) // q)]
        print(f'{steps[i-1][0]:04x}->{code:04x}', ' '.join('%5.1f' % v for v in b[:3]), '|', ' '.join('%5.1f' % v for v in b[3:]))
    t += d
