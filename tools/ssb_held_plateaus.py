#!/usr/bin/env python3
"""Analyze explicitly selected plateaus of a held-FSK IQ recording.

The native unmodulated carrier is the relative frequency reference, not an
absolute frequency standard. Window selection is explicit and reviewable.
This tool never opens a radio or SDR device.
"""
import argparse
import json
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly


def measure(z, fs, coarse_hz, windows):
    z = np.asarray(z)
    if z.ndim != 1 or not np.isfinite(z).all() or fs <= 0:
        raise ValueError("invalid IQ")
    if not windows or windows[0][0] != "carrier":
        raise ValueError("first plateau must be carrier reference")
    dec = max(1, int(fs / 32000))
    rate = fs / dec
    step = max(16, int(.004 * rate))
    t = np.arange(len(z)) / fs
    y = resample_poly(z * np.exp(-2j * np.pi * coarse_hz * t), 1, dec)
    prev = 0
    rows = []
    for label, start, end in windows:
        if not 0 <= prev <= start < end <= len(z)/fs:
            raise ValueError("invalid or overlapping plateau")
        prev = end
        q = y[round(start*rate):round(end*rate)]
        if len(q) < step * 4:
            raise ValueError("plateau too short")
        slopes = []
        for i in range(0, len(q)-step+1, step):
            phase = np.unwrap(np.angle(q[i:i+step]))
            slopes.append(np.polyfit(np.arange(step)/rate, phase, 1)[0]/(2*np.pi))
        med = float(np.median(slopes))
        rows.append(dict(label=label, start_s=start, end_s=end,
                         baseband_hz=coarse_hz+med,
                         phase_spread_hz=float(np.percentile(slopes,95)-np.percentile(slopes,5)),
                         magnitude=float(np.median(abs(q))), windows=len(slopes)))
    base = rows[0]["baseband_hz"]
    if rows[0]["magnitude"] <= 0:
        raise ValueError("empty carrier")
    for row in rows:
        row["relative_hz"] = row["baseband_hz"]-base
        row["relative_amplitude_db"] = float(20*np.log10(max(row["magnitude"],1e-20)/rows[0]["magnitude"]))
    return rows


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("iq",type=Path)
    p.add_argument("--fs",type=float,required=True)
    p.add_argument("--coarse-hz",type=float,required=True)
    p.add_argument("--windows",type=Path,required=True,help="JSON list of [label,start_s,end_s]")
    a=p.parse_args()
    print(json.dumps(measure(np.fromfile(a.iq,np.complex64),a.fs,a.coarse_hz,json.loads(a.windows.read_text())),indent=2))


if __name__=="__main__":
    main()
