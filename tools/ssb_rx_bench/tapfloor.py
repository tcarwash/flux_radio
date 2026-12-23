"""tapfloor.py OUT..: level around the IF against the tap's own floor, for rxlab.py tap captures.
dB below a full-scale sine in 2.4 kHz, so both readers share one scale. SPDX-License-Identifier: MIT"""
import json
import sys
from pathlib import Path

import numpy as np

FIF, BW = 8031.0, 2400.0        # FD6818B with REG_3D 0x2AAB: 162.550 and 129.996 MHz carriers sit here; the older K6 uses 16.9 kHz


def spectrum(x, fs):
    x = x - x.mean()
    n = 1024 if len(x) > 2000 else 256
    w = np.hanning(n)
    P = np.mean([np.abs(np.fft.rfft(x[i:i + n] * w)) ** 2 for i in range(0, len(x) - n + 1, n // 2)], 0)
    return np.fft.rfftfreq(n, 1 / fs), P * 2 / fs / (w ** 2).sum()


def load(d):
    j = json.loads((Path(d) / "tap.json").read_text())
    for i, c in enumerate(j["caps"]):
        x = np.load(Path(d) / f"tap{i:02d}_{c['how']}_{c['gain']}.npy").astype(float)
        if c["how"] == "g":
            yield c, x / c["clocks"], 96e6 / c["clocks"]
        elif c["how"] == "r":                       # running counts, one about every 96 clocks
            n, near = len(x), 96 * len(x)
            total = c["clocks"] + 65536 * round((near - c["clocks"]) / 65536)
            u = np.unwrap(x, period=65536)
            step = total / n
            k = 8                                   # sums of 8 readings, differenced: a triangle filter
            y = u[:n // k * k].reshape(-1, k).mean(1)
            yield c, 2 * np.diff(y) / (k * step) - 1, 96e6 / step / k
        elif c["clocks"]:
            yield c, x / 64, len(x) * 96e6 / c["clocks"]


if __name__ == "__main__":
    for d in sys.argv[1:]:
        print(d)
        rows = {}
        for c, x, fs in load(d):
            f, P = spectrum(x, fs)
            db = lambda a, b: 10 * np.log10(np.mean(P[(f > a) & (f < b)]) * BW / .5)
            pk = f[np.argmax(np.where((f > 3000) & (f < 40000), P, 0))]
            rows.setdefault((c["gain"], c["how"]), []).append(
                (c["rssi"] / 2 - 160, db(FIF - 1500, FIF + 1500), db(FIF - 4000, FIF + 4000), db(3e3, 7e3), db(28e3, 40e3), pk, x.std()))
        for (g, h), v in rows.items():
            m = np.mean(v, 0)
            print(f"  gain {g} {dict(g='gated   ', r='gated tri', d='DMA     ')[h]} rssi {m[0]:6.1f}  IF+-1.5k {m[1]:6.1f}  IF+-4k {m[2]:6.1f}  3-7k {m[3]:6.1f}  28-40k {m[4]:6.1f} dB  peak {m[5]:.0f} Hz  rms {m[6]:.4f}")
