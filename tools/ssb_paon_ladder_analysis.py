#!/usr/bin/env python3
"""Per-step level and phase slope of a PA-on ladder capture, aligned to key-up."""
import sys

import numpy as np
from scipy.signal import resample_poly

FS, LO, HZ = 1_024_000, 446_250_000, 446_000_000
CLOCK = 1.00203725   # measured K6 tick stretch
T0 = .0505             # detected key-up to first step (60 ms hold less PA ramp-up)


def load(path, rate=32000):
    z = np.fromfile(path, np.complex64)
    lo = z[FS // 10:FS // 4].mean()
    f = -281200.0        # receiver offset is measured per capture below
    y = resample_poly((z - lo) * np.exp(-2j * np.pi * f * np.arange(len(z)) / FS), 1, FS // rate)
    e = abs(y)
    on = np.flatnonzero(e > .3 * np.quantile(e, .995))[0]
    r = y[on + rate // 100:on + rate // 20]
    df = np.angle(np.vdot(r[:-1], r[1:])) * rate / 2 / np.pi
    y = y * np.exp(-2j * np.pi * df * np.arange(len(y)) / rate)
    return y, on, df, rate, np.median(e[:on - rate // 50])


if __name__ == '__main__':
    path = sys.argv[1]
    steps = eval('[' + open(sys.argv[2]).read().split('\n')[0].split(' ', 2)[2].replace('{', '(').replace('}', ')') + ']')
    y, on, df, rate, noise = load(path)
    ref = np.sqrt(np.mean(abs(y[on + rate // 100:on + rate // 20]) ** 2))
    print(f'df {df:.1f} ref {20*np.log10(ref):.1f} dBFS noise {20*np.log10(noise/ref):.1f} dBc')
    t = on / rate + T0
    for code, ticks in steps:
        d = ticks * 1e-4 * CLOCK
        n = 6
        w = [y[int((t + d * k / n) * rate):int((t + d * (k + 1) / n) * rate)] for k in range(n)]
        lv = [20 * np.log10(np.sqrt(np.mean(abs(q) ** 2)) / ref) for q in w]
        q = y[int((t + d * .6) * rate):int((t + d * .97) * rate)]
        fo = np.angle(np.vdot(q[:-1], q[1:])) * rate / 2 / np.pi
        rip = np.std(abs(q)) / np.mean(abs(q))
        print(f'{code:04x} ' + ' '.join(f'{v:6.1f}' for v in lv) + f'  ripple {rip:.3f} f {fo:+.0f}')
        t += d
