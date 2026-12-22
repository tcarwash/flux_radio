#!/usr/bin/env python3
"""Fit a small model of the K6 PA-current loop to captured runs: ssb_paon_model.py OUT.json BENCHDIR RUN[=MOD] ...

Output level = driver code level + gate bias gain b (dB). The loop drives b until the
PA current, a function of output level and b, equals the filtered APC target s:
  s' = (APC - s) / ts        b' = g (s - I(out, b))
"""
import json
import sys

import numpy as np
from scipy.optimize import least_squares

KNOTS = np.array([-34.0, -24, -18, -12.5, -8.4, -5, 0.0, 8.0])
START = np.array([57, 60, 62, 64, 67, 71, 77, 89.0])
NAMES = ['ts', 'gup', 'gdn', 'kb', 'b0'] + ['m%d' % i for i in range(len(KNOTS))]


def simulate(p, level, apc, dt, sub=2):
    """level (runs, slots) dB re 0xa2, apc (runs, slots) -> b (runs, slots), mean over the slot"""
    ts, gup, gdn, kb, b0 = p[:5]
    m = p[5:]
    s, b = apc[:, 0].astype(float), np.full(len(apc), b0)
    out = np.empty(level.shape)
    h = dt / sub
    for i in range(level.shape[1]):
        acc = 0
        for _ in range(sub):
            s = s + (apc[:, i] - s) * (1 - np.exp(-h / ts))
            e = s - np.interp(level[:, i] + b, KNOTS, m) - kb * b
            b = np.clip(b + h * np.where(e > 0, gup, gdn) * e, -25, 22)
            acc = acc + b
        out[:, i] = acc / sub
    return out


if __name__ == '__main__':
    import ssb_paon_learn as learn
    from ssb_paon_gen import CHIPS
    L, A, B, W = [], [], [], []
    for r in sys.argv[3:]:
        f, m = (r.split('=') + [r])[:2]
        meta, was, drv, got, bias, ok, ph = learn.measure(f'{sys.argv[2]}/mods/{m}.c', f'{sys.argv[2]}/iq/{f}.cf32')
        apc = learn.sent(f'{sys.argv[2]}/mods/{m}.c')[3]
        lv = dict((c[0], c[1]) for c in CHIPS[meta.get('chip', '4829')]['codes'])
        L.append([lv[v] for v in drv]), A.append(apc), B.append(bias), W.append(ok & (got > -42))
    n = min(map(len, L))
    L, A, B, W = (np.array([v[:n] for v in x], float) for x in (L, A, B, W))
    dt = 1000 / meta['rate']
    hold = len(L) > 3
    k = slice(0, -1) if hold else slice(None)
    still = np.array(CHIPS[meta.get('chip', '4829')]['still']).T

    def full(p):                              # the current curve is fitted as a start and rises
        return np.r_[p[:5], np.cumsum(p[5:])]

    def cost(p):
        f = full(p)
        s = np.interp(still[1], KNOTS, f[5:]) + f[3] * still[2] - still[0]
        return np.r_[((simulate(f, L[k], A[k], dt) - B[k]) * W[k])[W[k] > 0] / 3, s * 10, (f[5:] - START) / 10]
    rise = np.r_[START[0], np.diff(START)]
    p0 = np.r_[1.5, .3, .3, .1, 0, rise]
    lo = np.r_[.1, .01, .01, 0, -15, 40, np.full(len(rise) - 1, .1)]
    hi = np.r_[8, 5, 5, 3, 10, 70, np.full(len(rise) - 1, 30)]
    q = least_squares(cost, p0, bounds=(lo, hi), loss='soft_l1', diff_step=1e-3, x_scale=np.r_[1, .2, .2, .2, 3, np.full(len(rise), 2)], max_nfev=40)
    q.x = full(q.x)
    e = simulate(q.x, L, A, dt) - B
    for r, a, w, b in zip(sys.argv[3:], e, W > 0, B):
        print(r, 'bias rms %.1f dB, model misses by %.1f dB (median abs %.1f)' % (np.sqrt(np.mean(b[w] ** 2)), np.sqrt(np.mean(a[w] ** 2)), np.median(abs(a[w]))))
    print({k: round(float(v), 3) for k, v in zip(NAMES, q.x)}, '' if not hold else '(last run held out)')
    json.dump(dict(zip(NAMES, q.x.tolist())), open(sys.argv[1], 'w'))
