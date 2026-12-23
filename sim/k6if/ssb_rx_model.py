"""The software USB/LSB receiver (c/k6/mod/ssb_rx_dsp.h) on a PC: filters, sideband rejection, noise.

  python3 -m sim.k6if.ssb_rx_model filters   write c/k6/mod/ssb_rx_filters.h (needs SciPy)
  python3 -m sim.k6if.ssb_rx_model           compile the C and run it on tones through a 1-bit IF

SPDX-License-Identifier: MIT"""
import ctypes
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

MOD = Path(__file__).resolve().parents[2] / "c/k6/mod"
FIF, FS, FA, N1, N2 = 4250, 48000, 8000, 36, 80

HOST = r"""
#include "ssb_rx_dsp.h"
static sr_t s;
void run(const short *x, int n, short *y, int lsb, int agc) {
  int i; sr_init(&s, 4250, lsb);
  for (i = 0; i < n; i++) { if (!agc) s.gain = 4096; sr_in(&s, x[i]); if (i % 6 == 5) { int k = SR_TURNS; sr_round(&s); while (k--) sr_work(&s); } y[i / 6] = (short)s.out; }
}
/* A second-order 1-bit converter at 6.5 Mbit/s, read by a timer it gates: edges seen on whole clocks of
 * 96 MHz and high runs `skew` clocks too long, read four times in 2000 clocks once the stream is low. whole: sb_take. */
void tap(const double *a, const double *f, int m, double noise, int n, short *x, double skew, int whole) {
  double i1 = 0, i2 = 0, y = -1, t = 0, due = 0; int k = 0, j, h = 0; unsigned r = 1; long b = 0;
  long cnt = 0, up = 0; sb_t sb = {0}; unsigned short a0 = 0; double was = -1;
  double p[8] = {0};
  sb.bias = (int)(256 * 12 * (.0 + skew));
  while (k < n) {
    double v = 0;
    for (j = 0; j < m; j++) { p[j] += f[j] / 6.5e6; p[j] -= (int)p[j]; v += a[j] * __builtin_sin(6.283185307179586 * p[j]); }
    if (noise > 0) { r = r * 1664525u + 1013904223u; v += noise * ((double)r / 2147483648.0 - 1); }
    i1 += v - y; i2 += i1 - y; y = i2 >= 0 ? 1 : -1;
    t = b++ * (96.0 / 6.5) + .37;                    /* this bit starts */
    if (y > 0 && was < 0) up = (long)__builtin_ceil(t);
    if (y < 0 && was > 0) cnt += (long)__builtin_ceil(t + skew) - up;
    if (y < 0 && t >= due) {
      unsigned short ca = (unsigned short)cnt, ct = (unsigned short)(long)(t + 4);
      int v;
      if (whole) { if (sb_take(&sb, ca, ct, &v)) x[k++] = (short)v; }
      else if (!(++h & 3)) { x[k++] = (short)(16 * (unsigned short)(ca - a0) - 8 * (unsigned short)(ct - sb.t)); a0 = ca, sb.t = ct; }
      due += 500;
    }
    was = y;
  }
}
"""


def filters():
    from scipy import signal
    h1 = signal.remez(N1, [0, 1500, FA - 1500, FS / 2], [1, 0], fs=FS)
    h2 = signal.remez(N2, [0, 1200, 1540, FA / 2], [1, 0], weight=[1, 8], fs=FA)
    text = "/* Written by sim/k6if/ssb_rx_model.py. SPDX-License-Identifier: MIT */\n#ifndef SSB_RX_FILTERS_H\n#define SSB_RX_FILTERS_H\n"
    for name, h, n in (("1", h1, N1), ("2", h2, N2)):
        q = np.round(h * 32768).astype(int)
        lines = [", ".join(map(str, q[i:min(i + 12, n // 2)])) for i in range(0, n // 2, 12)]
        text += f"#define SR_N{name} {n}u\nstatic const int16_t sr_h{name}[{n // 2}] = {{\n  " + ",\n  ".join(lines) + "};\n"
    (MOD / "ssb_rx_filters.h").write_text(text + "#endif\n")


def lib():
    d = tempfile.mkdtemp()
    Path(d, "h.c").write_text(HOST)
    subprocess.run(["cc", "-O2", "-shared", "-fPIC", f"-I{MOD}", f"{d}/h.c", "-o", f"{d}/h.so", "-lm"], check=True)
    return ctypes.CDLL(f"{d}/h.so")


def ptr(a):
    return a.ctypes.data_as(ctypes.c_void_p)


def tap(so, tones, seconds=1.0, noise=0.0, skew=0.15, whole=1):
    """IF samples of carriers: [(offset from the dial in Hz, amplitude of full scale)]"""
    a, f = np.array([t[1] for t in tones], float), np.array([FIF + t[0] for t in tones], float)
    x = np.empty(int(FS * seconds), np.int16)
    so.tap(ptr(a), ptr(f), len(tones), ctypes.c_double(noise), len(x), ptr(x), ctypes.c_double(skew), whole)
    return x


def receive(so, x, lsb=0, agc=0):
    y = np.zeros(len(x) // 6 + 1, np.int16)
    x = np.ascontiguousarray(x, np.int16)
    so.run(ptr(x), len(x) // 6 * 6, ptr(y), lsb, agc)
    return y[:len(x) // 6].astype(float)


def level(y, hz, span=20):
    w = np.hanning(len(y))
    P = (np.abs(np.fft.rfft(y * w)) / w.sum() * 2) ** 2
    f = np.fft.rfftfreq(len(y), 1 / FA)
    return 10 * np.log10(P[np.abs(f - hz) < span].max() + 1e-9)


def main():
    so = lib()
    amp = 0.01                                                      # -40 dB: what 130 MHz gives on the bench
    print("carrier -40 dBFS; audio level in dB, wanted sideband at 1 kHz = 0")
    ref = level(receive(so, tap(so, [(1000, amp)]))[2000:], 1000)
    print("audio Hz   USB on USB   LSB on USB   USB on LSB   LSB on LSB")
    for f in (100, 200, 300, 500, 1000, 2000, 2700, 3000, 3300):
        r = [level(receive(so, tap(so, [(s * f, amp)]), l)[2000:], f) - ref for l in (0, 1) for s in (1, -1)]
        print("%6d   " % f + "   ".join("%8.1f  " % v for v in r))
    for whole, name in ((0, "one count a sample"), (1, "whole bits, triangle")):
        y = receive(so, tap(so, [(1000, amp)], whole=whole))[2000:]
        w = np.hanning(len(y))
        P = np.abs(np.fft.rfft(y * w)) ** 2
        f = np.fft.rfftfreq(len(y), 1 / FA)
        s = np.abs(f - 1000) < 20
        n = (f > 300) & (f < 2700) & ~s
        print("tone to noise in 300-2700 Hz, no receiver noise, %-22s %.1f dB" % (name, 10 * np.log10(P[s].sum() / P[n].sum())))
    y = receive(so, tap(so, [(700, .005), (1900, .005)]), 0, 1)
    print("two tones, gain control on: peak %d, 2nd half rms %d" % (np.abs(y[4000:]).max(), y[4000:].std()))


if __name__ == "__main__":
    filters() if sys.argv[1:] == ["filters"] else main()
