#!/usr/bin/env python3
"""Frequency and level per 6 ms of a held-FSK run: ssb_fd6818_analysis.py IQ.cf32"""
import sys

import numpy as np
from scipy.signal import decimate

z = np.fromfile(sys.argv[1], np.complex64)
n0 = 10240
k0 = int(np.argmax([np.mean(abs(z[i:i + n0]) ** 2) for i in range(0, len(z) - n0, n0)]))
f = np.fft.fftfreq(n0, 1 / 1024000)[np.argmax(abs(np.fft.fft(z[k0 * n0:][:n0] * np.hanning(n0))))]
print('strongest line %+.1f kHz from 446.000 MHz (SDR clock not calibrated)' % (f / 1e3 + 250))
z = z * np.exp(-2j * np.pi * f / 1024000 * np.arange(len(z)))
y = decimate(decimate(z, 8, ftype='fir'), 4, ftype='fir')
r = 32000
on = int(np.argmax(np.convolve(abs(y) > .3 * abs(y).max(), np.ones(64), 'valid') > 60))
y = y[on:]
ref = y[r // 100:r // 30]
f0 = np.angle(np.vdot(ref[:-1], ref[1:])) * r / 2 / np.pi
lv = np.sqrt(np.mean(abs(ref) ** 2))
print('reference offset %.0f Hz' % f0)
y = y * np.exp(-2j * np.pi * f0 * np.arange(len(y)) / r) / lv
n = r * 12 // 1000
for i in range(0, min(len(y), int(.62 * r)) - n, n):
    b = y[i:i + n]
    m = 10 * np.log10(np.mean(abs(b) ** 2) + 1e-12)
    if m > -25:
        print('%4d ms %6.1f dB %7.0f Hz' % (i * 1000 // r, m, np.angle(np.vdot(b[:-1], b[1:])) * r / 2 / np.pi))
if len(sys.argv) > 2:       # spectrum of a window, ms
    a, b = (int(v) * r // 1000 for v in sys.argv[2].split('-'))
    s = y[a:b] * np.hanning(b - a)
    P = 10 * np.log10(abs(np.fft.fftshift(np.fft.fft(s, 32000))) ** 2)
    F = np.arange(-16000, 16000)
    p = F[P.argmax()]
    print('strongest %d Hz' % p)
    for d in (-3000, -2000, -1000, 1000, 2000, 3000):
        w = abs(F - p - d) < 60
        print('  %+d Hz: %.1f dBc' % (d, P[w].max() - P.max()))
    lin = 10 ** (P / 10)
    near = abs(F - p) < 60
    print('  everything else within 8 kHz: %.1f dBc' % (10 * np.log10(lin[(abs(F - p) < 8000) & ~near].sum() / lin[near].sum())))
