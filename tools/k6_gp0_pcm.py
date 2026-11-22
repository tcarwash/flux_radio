#!/usr/bin/env python3
"""Offline validation/export of a bounded receive-only GP0 DMA PCM RAM capture.

No hardware access. Requires a returned, complete run and checks its
metadata, indexed sample rows, sample clock and raw DMA diagnostics.
Rejected/aborted DMA recordings MUST NOT be decoded or treated as packets.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import wave

import numpy as np

HEADER = re.compile(r"gp0pcm n=(\d+) fs=(\d+) lost=(\d+)")
STATS = re.compile(r"gp0pcm stats raw=(\d+) cyc=(\d+) wait=(\d+)")
IF = re.compile(r"gp0pcm ifcross=(\d+) bad=(\d+)")
ROW = re.compile(r"d8 ([0-9a-f]{4})([0-9a-f]+)")
END = re.compile(r"gp0pcm end n=(\d+)")


def parse_capture(record: dict) -> tuple[np.ndarray, dict]:
    if record.get("ram") is not True or record.get("returned") is not True:
        raise ValueError("GP0 capture did not complete as RAM job")
    lines = record.get("reports")
    if not isinstance(lines, list) or not lines:
        raise ValueError("missing GP0 capture reports")
    lead = [ln for ln in lines if ln.startswith("gp0wait ")]
    main = [ln for ln in lines if not ln.startswith("gp0wait ")]
    if (len(main) < 5 or
            not (header := HEADER.fullmatch(main[0])) or
            not (stats := STATS.fullmatch(main[1])) or
            not (ifline := IF.fullmatch(main[2])) or
            not (end := END.fullmatch(main[-1]))):
        raise ValueError("malformed or incomplete GP0 capture headers")
    n, fs, lost = map(int, header.groups())
    raw, cyc, wait = map(int, stats.groups())
    crossings, bad = map(int, ifline.groups())
    if (n not in (4096, 6144) or fs != 8000 or lost != 0 or
            record.get("result") != n or int(end[1]) != n or
            cyc < n*12000 or cyc >= (n+2)*12000 or
            wait > cyc or raw < n*128 or raw > n*1024 or
            crossings < n//3 or crossings > n*4 or
            bad > raw):
        raise ValueError("GP0 capture bounds, sample time or DMA loss invalid")
    if (len(lead) != 2 or
            re.fullmatch(r"gp0wait armed floor=\d+", lead[0]) is None or
            lead[1] != "gp0wait hit"):
        raise ValueError("missing ordered GP0 RSSI trigger")
    values = bytearray()
    for row in main[3:-1]:
        match = ROW.fullmatch(row)
        if not match or (len(match[2]) % 2) or not (1 <= len(match[2])//2 <= 24):
            raise ValueError("invalid GP0 sample row")
        offset = int(match[1], 16)
        if offset != len(values):
            raise ValueError("GP0 sample row missing, duplicated or out of order")
        values.extend(bytes.fromhex(match[2]))
        if len(values) > n:
            raise ValueError("excess GP0 sample data")
    if len(values) != n:
        raise ValueError("incomplete GP0 PCM sample stream")
    metadata = dict(samples=n, nominal_rate_hz=fs,
                    raw_dma_samples=raw, captured_timer_cycles=cyc,
                    busy_poll_wait_cycles=wait, gap_samples=lost,
                    fm_if_crossings=crossings, bad_if_periods=bad,
                    rssi_reports=lead, receive_only=True,
                    hardware_continuous_capture_verified=False)
    return np.frombuffer(bytes(values), dtype=np.uint8), metadata


def export_capture(input_file: Path, output_prefix: Path) -> dict:
    samples, meta = parse_capture(json.loads(input_file.read_text()))
    paths = [Path(str(output_prefix)+suffix)
             for suffix in (".npz", ".meta.json", ".wav")]
    if any(p.exists() for p in paths):
        raise ValueError("refusing to overwrite a saved GP0 capture")
    output_prefix.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(paths[0], samples=samples,
                        measured_sample_rate_hz=float(meta["nominal_rate_hz"]))
    paths[1].write_text(json.dumps(meta, indent=2)+"\n")
    centered = samples.astype(np.float64) - np.mean(samples)
    peak = float(np.max(np.abs(centered)))
    wav = np.zeros(len(samples), dtype=np.int16)
    if peak:
        wav = np.rint(np.clip(centered/peak*.8, -1, 1)*32767).astype(np.int16)
    with wave.open(str(paths[2]), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(meta["nominal_rate_hz"])
        out.writeframes(wav.tobytes())
    return meta


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="K6 RAM result JSON")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    print(json.dumps(export_capture(args.input, args.out), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
