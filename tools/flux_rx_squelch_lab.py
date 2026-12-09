#!/usr/bin/env python3
"""Deterministic RSSI-only squelch simulation using the actual shared C code.

This is a synthetic model, not a receiver calibration or BER/audio test.
The simulator rebuilds the tiny C state machine and reports false-open time
for several Gaussian noise floors, threshold presets and 6 s signals.
No radio access, flash, network, or persistent settings are involved.
SPDX-License-Identifier: MIT
"""
from __future__ import annotations

import argparse
import ctypes as C
import json
import math
import random
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Gate(C.Structure):
    _fields_ = [
        ("open_dbm", C.c_int16),
        ("close_dbm", C.c_int16),
        ("is_open", C.c_uint8),
        ("above", C.c_uint8),
        ("below", C.c_uint8),
    ]


def load_gate():
    with tempfile.TemporaryDirectory(prefix="flux-squelch-lab-") as td:
        output = Path(td) / "gate.so"
        subprocess.run(
            [
                "cc", "-std=c99", "-O2", "-fPIC", "-shared", "-Wall",
                "-Wextra", "-Werror", "-I", str(ROOT / "c/common"),
                str(ROOT / "c/common/flux_rx_squelch.c"), "-o", str(output),
            ],
            check=True,
        )
        dll = C.CDLL(str(output))
        dll.flux_rx_squelch_init.argtypes = [C.POINTER(Gate), C.c_int, C.c_uint]
        dll.flux_rx_squelch_init.restype = C.c_int
        dll.flux_rx_squelch_sample.argtypes = [C.POINTER(Gate), C.c_int]
        dll.flux_rx_squelch_sample.restype = C.c_int
        # Library stays loaded by ctypes even after temporary file cleanup.
        return dll


def simulate(lib, *, floor=-125.0, sigma=3.0, threshold=-100,
             seconds=120, seed=703, signal_dbm=None, signal_seconds=6):
    if seconds <= 0 or sigma < 0:
        raise ValueError("seconds must be positive and sigma nonnegative")
    gate = Gate()
    if not lib.flux_rx_squelch_init(C.byref(gate), threshold, 6):
        raise ValueError("invalid threshold")
    r = random.Random(seed)
    samples = max(1, int(seconds / 0.3))
    open_samples = 0
    open_events = 0
    close_events = 0
    signal_start = samples // 3
    signal_stop = signal_start + int(signal_seconds / 0.3)
    during_signal = 0
    signal_detected = 0
    for i in range(samples):
        dbm = floor + r.gauss(0.0, sigma)
        if signal_dbm is not None and signal_start <= i < signal_stop:
            # Power addition in dB: weak FM energy above the noise floor.
            dbm = 10.0 * math.log10(10.0 ** (dbm / 10.0) +
                                    10.0 ** (signal_dbm / 10.0))
        change = lib.flux_rx_squelch_sample(C.byref(gate), round(dbm))
        open_events += change == 1
        close_events += change == -1
        open_samples += bool(gate.is_open)
        if signal_start <= i < signal_stop and signal_dbm is not None:
            during_signal += 1
            signal_detected += bool(gate.is_open)
    return {
        "noise_floor_dbm": floor, "noise_sigma_db": sigma,
        "open_threshold_dbm": threshold, "samples": samples,
        "open_events": open_events, "close_events": close_events,
        "open_fraction": round(open_samples / samples, 4),
        "signal_open_fraction": round(signal_detected / during_signal, 4)
        if during_signal else None,
        "synthetic_only": True,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=120)
    parser.add_argument("--sigma-db", type=float, default=3.0)
    parser.add_argument("--seed", type=int, default=703)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    lib = load_gate()
    results = [
        simulate(lib, floor=floor, sigma=args.sigma_db,
                 threshold=threshold, seconds=args.seconds, seed=args.seed)
        for floor in (-125, -115, -105, -95)
        for threshold in (-110, -100, -90)
    ]
    results += [
        simulate(lib, floor=-125, sigma=args.sigma_db,
                 threshold=threshold, seconds=args.seconds,
                 seed=args.seed, signal_dbm=-95, signal_seconds=6)
        for threshold in (-110, -100, -90)
    ]
    if args.json:
        print(json.dumps({"model":"synthetic Gaussian RSSI, 300 ms polling",
                          "hysteresis_db":6, "samples_to_open":2,
                          "samples_to_close":3, "results":results},indent=2))
    else:
        print("Synthetic RSSI model ONLY; not hardware calibration")
        print("Noise floor / threshold / false-open or open fraction / events")
        for x in results:
            print(f"{x['noise_floor_dbm']:>4} dBm / "
                  f"{x['open_threshold_dbm']:>4} dBm / "
                  f"{x['open_fraction']:>6.1%} open / "
                  f"{x['open_events']:>2} opens" +
                  (f" / {x['signal_open_fraction']:>6.1%} of 6s signal"
                   if x["signal_open_fraction"] is not None else ""))


if __name__ == "__main__":
    main()
