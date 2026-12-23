#!/usr/bin/env python3
"""Measured level/phase per (APC, driver) word in a speech or two-tone run, against the sent phase."""
import json
import re
import sys

import numpy as np
import mini_fmssb as mf
from ssb_paon_gen import CHIPS
from ssb_paon_ladder_analysis import load


def words(text, name, n):
    v = re.search(name + r'\[\]=\{([^}]*)\}', text).group(1).replace('\n', '').split(',')
    return np.array([int(w, 16) >> 4 * k & 15 for w in v if w.strip() for k in range(8)])[:n]


def sent(mod):
    text = open(mod).read()
    meta = json.loads(text.split('\n')[0][3:])
    n = int(re.search(r'SP_N (\d+)u', text).group(1))
    seq = np.array([int(v) for v in re.search(r'sp_ph\[SP_N\]=\{([^}]*)\}', text).group(1).split(',')])
    drv = [int(v, 16) for v in re.search(r'sp_drv\[\]=\{([^}]*)\}', text).group(1).split(',')]
    apc = [int(v) for v in re.search(r'sp_apc\[\]=\{([^}]*)\}', text).group(1).split(',')]
    return meta, seq, np.array(drv)[words(text, 'sp_am', n)], np.array(apc)[np.repeat(words(text, 'sp_ap', n // 2), 2)]


def align(mod, iq, r=32000):
    """-> meta, drv, apc per slot; received samples on the slot grid with the sent phase removed."""
    meta, seq, drv, apc = sent(mod)
    y, on, df, r, noise = load(iq, r)
    ref = np.sqrt(np.mean(abs(y[on + r // 100:on + r // 28]) ** 2))
    g, h = mf.gain_table(json.loads(CHIPS[meta.get('chip', '4829')]['cal'].read_text()))
    slot = CHIPS[meta.get('chip', '4829')]['clock'] / meta['rate']
    N = int(len(seq) * slot * r)
    idx = np.minimum((np.arange(N) / r / slot).astype(int), len(seq) - 1)
    ph = 2 * np.pi * np.cumsum(np.interp(seq, g, h)[idx]) / r
    m, best = np.exp(-1j * ph), (0,)
    B = r // 50
    for k in range(int(.16 * r), int(.27 * r), 4):
        q = y[on + k:on + k + N] * m[:len(y) - on - k]
        q = q[:len(q) // B * B].reshape(-1, B)
        s = abs((q / (abs(q) + 1e-4)).mean(1)).sum()
        if s > best[0]:
            best = (s, k)
    k = best[1]
    q = y[on + k:on + k + N] * m / ref
    w = q / np.sqrt(abs(q) + 1e-4)
    car = np.convolve(w, np.hanning(r // 12), 'same')
    return meta, seq, drv, apc, idx, q * np.exp(-1j * np.angle(car)), k / r


if __name__ == '__main__':
    meta, seq, drv, apc, idx, q, t0 = align(*sys.argv[1:3])
    r, slot = 32000, CHIPS[meta.get('chip', '4829')]['clock'] / meta['rate']
    print('grid starts %.2f ms after key-up' % (t0 * 1e3))
    # settled part of each slot: the last half
    fr = (np.arange(len(idx)) / r / slot) % 1
    s = np.zeros(len(seq), complex)
    c = np.zeros(len(seq))
    np.add.at(s, idx[fr > .5], q[fr > .5])
    np.add.at(c, idx[fr > .5], 1)
    s /= np.maximum(c, 1)
    np.savez('/tmp/ident.npz', s=s, drv=drv, apc=apc)
    for lag in (0, 1, 2):
        print('lag', lag)
        for d in sorted(set(drv), reverse=True):
            v = s[lag:][drv[:len(drv) - lag] == d]
            lv = 20 * np.log10(abs(v) + 1e-6)
            print(f'  {d:02x} n {len(v):4d} level {np.median(lv):6.1f} (10-90% {np.quantile(lv,.1):6.1f} {np.quantile(lv,.9):6.1f})'
                  f' phase {np.degrees(np.angle((v/np.sqrt(abs(v)+1e-6)).mean())):+4.0f}')
