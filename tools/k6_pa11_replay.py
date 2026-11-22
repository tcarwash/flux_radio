#!/usr/bin/env python3
"""Replay a saved K6 PA11 recording through the CRC-verified Bell 202 bench.

Offline only: reads a previously saved capture JSON or lossless samples NPZ.
No serial device, SDR, radio, firmware, network or transmit access.
Retains the original sample counts and measured sample rate; never decodes
the normalized listening WAV. A flag or strong tone is not an AX.25 frame.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from k6_pa11_pcm import parse_capture
from k6_pa11_d74_trigger import tone_profile


def load_recording(path: Path) -> tuple[np.ndarray, float]:
    """Load the *original* bounded sample counts and measured capture rate."""
    if path.suffix == ".json":
        samples, metadata = parse_capture(json.loads(path.read_text(encoding="utf-8")))
        rate = float(metadata["measured_sample_rate_hz"])
    elif path.suffix == ".npz":
        with np.load(path, allow_pickle=False) as data:
            if not {"samples", "measured_sample_rate_hz"} <= set(data.files):
                raise ValueError("NPZ must contain samples and measured_sample_rate_hz")
            samples = data["samples"]
            rate_data = data["measured_sample_rate_hz"]
            if rate_data.shape != ():
                raise ValueError("sample rate must be a scalar")
            rate = float(rate_data)
    else:
        raise ValueError("expected an exported .npz or original RAM .json capture")
    if (samples.ndim != 1 or not 256 <= samples.size <= 8192
            or samples.dtype not in (np.dtype("uint8"), np.dtype("uint16"))):
        raise ValueError("expected 256..8192 unsigned integer PA11 counts")
    if not np.isfinite(rate) or not 6000 < rate < 192000:
        raise ValueError("invalid measured PA11 sample rate")
    return samples, rate


def replay(path: Path) -> dict:
    samples, rate = load_recording(path)
    report = tone_profile(samples, rate)
    # The stored path is diagnostic provenance, never evidence of reception.
    report["input"] = str(path)
    report["receive_only"] = True
    return report


def source_matches(report: dict, source: str) -> bool:
    """Exact source match; do not confuse path or arbitrary payload text."""
    return any(f["ax25"].split(">", 1)[0] == source
               for f in report.get("frames", []))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path, help="raw RAM result .json or lossless sample .npz")
    p.add_argument("--report", type=Path, help="write a NEW JSON summary (never overwrite)")
    p.add_argument("--expect-source", help="require a CRC-valid frame from this exact source")
    args = p.parse_args(argv)
    if args.report and args.report.exists():
        p.error("refusing to overwrite an existing replay result")
    result = replay(args.input)
    print(json.dumps(result, indent=2))
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open("x", encoding="utf-8") as out:
            json.dump(result, out, indent=2)
            out.write("\n")
    if args.expect_source and not source_matches(result, args.expect_source):
        print("Expected source NOT found in a CRC-valid AX.25 frame.", flush=True)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
