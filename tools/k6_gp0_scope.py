#!/usr/bin/env python3
"""Offline GP0/R175 CH1/CH2 trace comparison for Hantek UI31 CSV.

Accepts the *audited* Hantek companion export with columns:
sample_index, nominal_seconds, ch1_raw, ch2_raw. CH1 is intended for
MCU PB1; CH2 for RFIC GP0. Values are uncalibrated ADC codes at nominal
1 kS/s, not volts. No serial port, radio or scope is touched.

This tool can establish coarse raw-code co-variation. It CANNOT clear
Gate A's independent voltage, grounding, current or high-Z requirements.
"""
import argparse
import csv
import json
import math
from pathlib import Path
import statistics

FIELDS = ["sample_index", "nominal_seconds", "ch1_raw", "ch2_raw"]
RATE = 1000  # Hantek UI31 fixed acquisition path (nominal only).


def read_trace(path):
    a, b = [], []
    with Path(path).open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != FIELDS:
            raise ValueError(f"Expected Hantek UI31 CSV fields {FIELDS}")
        previous = None
        for number, row in enumerate(reader, 2):
            try:
                index = int(row["sample_index"])
                at = float(row["nominal_seconds"])
                x, y = int(row["ch1_raw"]), int(row["ch2_raw"])
            except (ValueError, TypeError) as exc:
                raise ValueError(f"Invalid sample at CSV line {number}") from exc
            if (index < 0 or (previous is not None and index != previous + 1)
                    or not math.isfinite(at) or abs(at - index / RATE) > .0006
                    or not 0 <= x <= 255 or not 0 <= y <= 255):
                raise ValueError(f"Discontinuity or uncalibrated-data error at line {number}")
            a.append(x); b.append(y); previous = index
    if len(a) < 200:
        raise ValueError("Need >=200 consecutive samples (nominal 0.2 s)")
    return a, b


def quantile(values, q):
    v = sorted(values)
    pos = (len(v) - 1) * q
    i = int(pos)
    return v[i] * (1 - (pos - i)) + v[min(i + 1, len(v) - 1)] * (pos - i)


def channel(values):
    q05, q95 = quantile(values, .05), quantile(values, .95)
    level = (q05 + q95) / 2
    # 10 raw codes is a heuristic signal-vs-noise threshold, not volts.
    active = q95 - q05 >= 10
    bits = [v >= level for v in values]
    transitions = sum(p != q for p, q in zip(bits, bits[1:])) if active else 0
    return {"min_raw": min(values), "max_raw": max(values),
            "p05_raw": round(q05, 2), "p95_raw": round(q95, 2),
            "span_p05_p95_raw": round(q95 - q05, 2),
            "mean_raw": round(statistics.fmean(values), 2),
            "level_transitions": transitions, "level_activity_detected": active}


def correlation(a, b):
    mx, my = statistics.fmean(a), statistics.fmean(b)
    ax = [x - mx for x in a]; by = [y - my for y in b]
    dx = math.sqrt(sum(x * x for x in ax))
    dy = math.sqrt(sum(y * y for y in by))
    if dx < 1e-6 or dy < 1e-6:
        return None
    return sum(x * y for x, y in zip(ax, by)) / (dx * dy)


def analyze(a, b):
    if len(a) != len(b) or len(a) < 200:
        raise ValueError("Both channels require >=200 paired samples")
    one, two = channel(a), channel(b)
    # Search a small *nominal* lag range; do not claim an electrical
    # rise/fall time or hardware synchronization from these samples.
    lag_corr = []
    for lag in range(-5, 6):
        if lag < 0:
            x, y = a[-lag:], b[:lag]
        elif lag > 0:
            x, y = a[:-lag], b[lag:]
        else:
            x, y = a, b
        c = correlation(x, y)
        if c is not None:
            lag_corr.append((c, lag))
    best = max(lag_corr) if lag_corr else None
    tracking = bool(best and best[0] >= 0.8 and
                    one["level_transitions"] >= 8 and
                    two["level_transitions"] >= 8)
    return {
        "samples": len(a), "nominal_duration_s": round(len(a) / RATE, 3),
        "nominal_sample_rate_hz": RATE,
        "ch1_mcu_pb1": one, "ch2_rfic_gp0": two,
        "best_positive_correlation": round(best[0], 4) if best else None,
        "best_lag_samples_nominal": best[1] if best else None,
        "raw_levels_track": tracking,
        "interpretation": ("Channels co-vary in raw codes at the nominal sample rate."
                           if tracking else "Raw-code correlation inconclusive."),
        "voltage_calibrated": False,
        "r175_contention_current_measured": False,
        "rfic_output_high_impedance_proven": False,
        "gate_a_cleared": False,
        "rf_modulation_proven": False,
        "limitations": [
            "Raw ADC codes are not calibrated volts; do not infer safe logic levels.",
            "Nominal 1 kS/s is insufficient to measure 32 us edges or ringing.",
            "Correlation does not prove disabled RFIC output is high impedance.",
            "CSV alone cannot independently verify original transport audit.",
            "Operator must verify probe grounding, rails, voltages and both sides of R175."
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv", type=Path, help="Audited Hantek UI31 CH1/CH2 CSV")
    parser.add_argument("--json", type=Path, help="New JSON report (never overwrite)")
    args = parser.parse_args(argv)
    try:
        result = analyze(*read_trace(args.csv))
        if args.json:
            with args.json.open("x", encoding="utf-8") as f:
                json.dump(result, f, indent=2)
                f.write("\n")
        print(json.dumps(result, indent=2))
    except (ValueError, OSError) as exc:
        parser.exit(2, f"GP0 scope trace rejected: {exc}\n")

if __name__ == "__main__":
    main()
