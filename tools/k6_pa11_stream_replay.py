#!/usr/bin/env python3
"""Replay a saved PA11 sample file through bounded numbered PCM chunks.

Host/offline only. Not a radio command, and NOT evidence of a continuous
PA11 hardware sampler. An artificial slow consumer can make the queue
overflow; lost audio is counted, never silently joined to new samples.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modem import aprs
from modem.pa11_stream import BoundedAX25Consumer, BoundedChunkRing
from k6_pa11_replay import load_recording


def replay_chunks(path: Path, *, chunk_samples: int = 128,
                  slots: int = 8, drain_every: int = 4,
                  window_samples: int = 8192,
                  hop_samples: int = 1024) -> dict:
    samples, fs = load_recording(path)
    ring = BoundedChunkRing(slots=slots, max_chunk_samples=chunk_samples)
    consumer = BoundedAX25Consumer(
        fs, window_samples=window_samples, hop_samples=hop_samples)
    found = []

    def drain():
        while (next_chunk := ring.pop()) is not None:
            found.extend(consumer.feed(next_chunk))

    for number, offset in enumerate(range(0, len(samples), chunk_samples), start=1):
        ring.push(offset, samples[offset:offset+chunk_samples])
        if number % drain_every == 0:
            drain()
    drain()
    found.extend(consumer.finish())
    return dict(
        input=str(path), receive_only=True,
        hardware_continuous_capture_verified=False,
        samples=int(len(samples)), sample_rate_hz=fs,
        duration_s=round(len(samples)/fs, 3),
        chunk_samples=chunk_samples, queue_slots=slots,
        drain_every=drain_every, source_samples=ring.source_samples,
        accepted_samples=ring.accepted_samples,
        dropped_samples=ring.dropped_samples,
        queue_high_water_chunks=ring.high_water_chunks,
        missing_samples=consumer.missing_samples,
        resyncs=consumer.resets, windows_decoded=consumer.windows_decoded,
        peak_decoder_samples=consumer.peak_buffer_samples,
        crc_valid_ax25_frames=len(found),
        frames=[dict(ax25=aprs.describe(hit["frame"]),hex=hit["hex"],
                     start_s=hit["start_s"],end_s=hit["end_s"],
                     decoder=hit["decoder"]) for hit in found])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path,
                        help="saved PA11 RAM capture .json or lossless .npz")
    parser.add_argument("--chunk-samples", type=int, default=128)
    parser.add_argument("--queue-slots", type=int, default=8)
    parser.add_argument("--drain-every", type=int, default=4,
                        help="simulate consumer scheduling every N producer chunks")
    parser.add_argument("--window-samples", type=int, default=8192)
    parser.add_argument("--hop-samples", type=int, default=1024)
    parser.add_argument("--expect-source", default=None,
                        help="exit 2 unless a CRC-valid frame has this source")
    parser.add_argument("--report", type=Path, help="write NEW report; never overwrite")
    args = parser.parse_args(argv)
    if args.drain_every < 1 or args.drain_every > 100000:
        parser.error("invalid drain period")
    if args.report and args.report.exists():
        parser.error("refusing to overwrite an existing report")
    report = replay_chunks(
        args.input, chunk_samples=args.chunk_samples,
        slots=args.queue_slots, drain_every=args.drain_every,
        window_samples=args.window_samples, hop_samples=args.hop_samples)
    print(json.dumps(report, indent=2))
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open("x", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
            f.write("\n")
    if args.expect_source and not any(
            frame["ax25"].split(">", 1)[0] == args.expect_source
            for frame in report["frames"]):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
