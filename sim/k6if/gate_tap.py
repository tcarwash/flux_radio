"""Noise floor of the GP0 IF tap (code 13, 16.927 kHz) by how the bit stream is read.

  python3 -m sim.k6if.gate_tap           model: DMA polling against the comparator + gated timer
  python3 -m sim.k6if.gate_tap LOG.gz..  the floor in gp0cap's real no-carrier captures (pass 0)

The gated timer adds up every clock the stream is high, so a snapshot every N clocks is a boxcar
average that misses no bit. Figures are dB below a full-scale sine, in 2.4 kHz beside the IF.
SPDX-License-Identifier: MIT"""
import gzip
import sys

import numpy as np

FCLK, FIF, MCU = 6.5e6, 26e6 / 1536, 96e6
BW = 2400.0


def stream(x):
    """second-order 1-bit sigma-delta, as sdm.c"""
    out = np.empty(len(x), np.int8)
    i1 = i2 = 0.0
    y = 1
    for k, v in enumerate(x):
        i1 += v - y
        i2 += i1 - y
        y = 1 if i2 >= 0 else -1
        out[k] = y
    return out


def dma(bits, fdma=5.49e6, jit=0.3, n=64, seed=1):
    """the pin read by a DMA channel, n reads summed (gp0dma, gp0cap)"""
    rng = np.random.default_rng(seed)
    k = np.arange(int(len(bits) * fdma / FCLK) - 2)
    at = (k + 0.5 + jit * (rng.random(len(k)) - 0.5)) * FCLK / fdma
    s = bits[np.minimum(at.astype(int), len(bits) - 1)].astype(float)
    m = len(s) // n
    return s[:m * n].reshape(m, n).mean(1), fdma / n


def gate(bits, clocks, off=0.37, skew=0.0):
    """TIM3 gated by the stream, read every `clocks` MCU clocks. Edges are seen on whole clocks.
    skew: how much longer (clocks) a high run looks than it is"""
    e = np.flatnonzero(np.diff(bits)) + 1
    t = e * MCU / FCLK + off
    up = bits[e] > 0
    if not up[0]:
        t, up = t[1:], up[1:]
    m = len(t) // 2 * 2
    r, f = np.ceil(t[0:m:2]), np.ceil(t[1:m:2] + skew)
    cum = np.concatenate([[0], np.cumsum(f - r)])
    g = np.arange(r[0] + clocks, f[-1] - clocks, clocks)
    i = np.searchsorted(r, g, side="right") - 1            # the run each snapshot falls in or after
    c = cum[i] + np.minimum(g, f[i]) - r[i]
    return 2 * np.diff(c) / clocks - 1, MCU / clocks


def floor(x, fs, tone=None, span=6000.0):
    """dB re a full-scale sine of the noise in BW, from the median bin within +-span of the IF"""
    w = np.hanning(len(x))
    X = np.abs(np.fft.rfft((x - x.mean()) * w)) ** 2 / (w ** 2).sum() * 2 / fs   # one-sided PSD
    f = np.fft.rfftfreq(len(x), 1 / fs)
    s = np.abs(f - FIF) < span
    if tone:
        s &= np.abs(f - tone) > 300
    psd = np.median(X[s]) / np.log(2)
    return 10 * np.log10(psd * BW / 0.5)


def model():
    n = 1 << 21                                                      # 0.32 s
    t = np.arange(n) / FCLK
    rng = np.random.default_rng(3)
    for name, amp, nz in (("quiet tone", 0.01, 0.0), ("tone + receiver noise 0.05 rms", 0.01, 0.05)):
        w = np.zeros(n)
        if nz:                                                       # +-8 kHz of noise at the IF
            m = n // 128 + 2
            g = rng.normal(0, nz, (2, m))
            k = np.arange(n) / 128
            c = [np.interp(k, np.arange(m), v) for v in g]
            ph = 2 * np.pi * FIF * t
            w = c[0] * np.cos(ph) - c[1] * np.sin(ph)
        b = stream(amp * np.cos(2 * np.pi * (FIF + 1000) * t) + w)
        print(name)
        x, fs = b.astype(float), FCLK
        print("  every bit, ideal           %6.1f dB" % floor(x, fs, FIF + 1000))
        for j in (0.0, 0.3):
            print("  DMA 5.49 MS/s, jitter %.1f  %6.1f dB" % (j, floor(*dma(b, jit=j), FIF + 1000)))
        for c, txt in ((1418, "4 x IF"), (709, "8 x IF"), (354, "16 x IF")):
            print("  gated timer, %-8s      %6.1f dB   skew 1 clock %6.1f dB" % (
                txt, floor(*gate(b, c), FIF + 1000), floor(*gate(b, c, skew=1.0), FIF + 1000)))


def captures(paths):
    sys.path.insert(0, "tools")
    import k6_ifcap
    for p in paths:
        caps = k6_ifcap.parse(gzip.open(p, "rt", errors="replace").read().splitlines())
        caps = caps.values() if isinstance(caps, dict) else caps
        for c in caps:
            if c["pass_"] == 0 and not c["lost"]:
                x = np.asarray(c["x"], float) / 64
                fs = c["ks"] * 1000 / 64
                f = np.fft.rfftfreq(len(x), 1 / fs)
                X = np.abs(np.fft.rfft((x - x.mean()) * np.hanning(len(x)))) ** 2
                X *= 2 / fs / (np.hanning(len(x)) ** 2).sum()
                band = lambda a, b: 10 * np.log10(np.mean(X[(f > a) & (f < b)]) * BW / 0.5)
                print(p.split("/")[-1], "gain", c["gain"], "rssi", c["rssi"],
                      "IF+-4k %.1f  6-10k %.1f  25-30k %.1f  35-40k %.1f dB" % (
                          band(FIF - 4000, FIF + 4000), band(6e3, 1e4), band(25e3, 30e3), band(35e3, 40e3)))


if __name__ == "__main__":
    captures(sys.argv[1:]) if len(sys.argv) > 1 else model()
