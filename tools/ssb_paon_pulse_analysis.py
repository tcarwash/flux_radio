#!/usr/bin/env python3
"""Envelope and phase around short register pulses, in 0.5 ms bins from the write."""
import sys

import numpy as np
from ssb_paon_ladder_analysis import CLOCK, T0, load

if __name__ == '__main__':
    steps = eval('[' + open(sys.argv[2]).read().split('\n')[0].split(' ', 2)[2].replace('{', '(').replace('}', ')') + ']')
    y, on, df, rate, noise = load(sys.argv[1])
    ref = np.sqrt(np.mean(abs(y[on + rate // 100:on + rate // 20]) ** 2))
    t, q = on / rate + T0, rate // 2000
    short = min(s[1] for s in steps)
    for code, ticks in steps:
        d = ticks * 1e-4 * CLOCK
        if ticks == short:
            a, n = int(t * rate), int(d * rate) // q
            pre = y[a - rate // 100:a - rate // 1000]
            k = np.arange(len(pre))
            p = np.polyfit(k, np.unwrap(np.angle(pre)), 1)
            m = np.sqrt(np.mean(abs(pre) ** 2))
            z = y[a - rate // 100:a + (n + 16) * q]
            z = (z * np.exp(-1j * np.polyval(p, np.arange(len(z)))) / m)[rate // 100:]
            b = z[:len(z) // q * q].reshape(-1, q)
            lv = 20 * np.log10(np.sqrt((abs(b) ** 2).mean(1)) + 1e-6)
            ph = np.degrees(np.angle(b.mean(1)))
            print(f'{code:04x} base {20*np.log10(m/ref):6.2f} |', ' '.join(f'{v:5.1f}' for v in lv[:n]), '||',
                  ' '.join(f'{v:5.1f}' for v in lv[n:n + 16]), '| ph', ' '.join(f'{v:4.0f}' for v in ph[:n]))
        t += d
