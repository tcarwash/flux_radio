#!/usr/bin/env python3
"""Offline control-vs-RAM-micro Sotto GP0 PCM/FSK timing comparison.

This runs actual ARMv6-M K6 modules in the virtual link with a synthetic
DMA PCM producer and native FSK/RX path. SPI latency, cpi, and ADC cycles
are explicitly *modeled*, not measured on hardware. It never touches a
device, serial port, SDR, catalog or radio bench lock.

Usage:
  python3 tools/k6_sotto_micro_timing.py --out /tmp/sotto-micro-timing.json
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

import numpy as np
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.k6emu.rf.virtual_link import Channel
from tools.k6_sotto_virtual_link import accepted, prepare, trial


def metric(r):
    keys = ("module_sha256", "module_bytes", "module_return", "samples",
            "samples_expected", "pcm_lost", "pcm_highwater", "spi_reads",
            "keyed_reads", "keyed_read_bytes", "codec_frames", "codec_exact",
            "received", "first_rf_ms", "lease_expired", "stack_bytes")
    return {**{k: r[k] for k in keys}, "accepted": accepted(r),
            "session_complete": r["session"]["complete"],
            "valid_packets": r["session"]["valid"],
            "invalid_packets": r["session"]["invalid"],
            "wall_seconds": r["wall_seconds"]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--samples", type=int, default=3280)
    p.add_argument("--cpi", type=float, default=1.5)
    p.add_argument("--adc-cycles", type=int, default=2400)
    p.add_argument("--spi-us", type=float, default=34)
    p.add_argument("--bytes-us", type=float, nargs="+", default=[1.5, 2.0])
    a = p.parse_args()
    assert 800 < a.samples <= 24000 and len(a.bytes_us) > 0
    x = np.arange(a.samples)
    pcm = (9000 * np.sin(2 * np.pi * 320 * x / 8000)).astype("<i2")
    with tempfile.TemporaryDirectory(prefix="sotto-micro-timing-") as d:
        artifacts = {}
        for name in ("baseline", "micro"):
            work = Path(d) / name
            work.mkdir()
            artifacts[name] = prepare(ROOT, work, pcm=pcm, gp0=True, ram_micro=(name == "micro"))
        assert artifacts["micro"]["reference"] == artifacts["baseline"]["reference"], "reference input fixture changed"
        data = {"model": "K6 physical GP0 simulated by PCM producer; module, codec, FSK and SDR receiver are machine code/native",
                "physical_test": False, "samples": a.samples,
                "cpi": a.cpi, "adc_cycles": a.adc_cycles, "spi_us": a.spi_us,
                "scenarios": []}
        for byte_us in a.bytes_us:
            record = {"spi_byte_us": byte_us}
            for name in ("baseline", "micro"):
                r = trial(artifacts[name], Channel(), cpi=a.cpi,
                          spi_us=a.spi_us, spi_byte_us=byte_us,
                          adc_cycles=a.adc_cycles, capture_codec=True)
                record[name] = metric(r)
                record[name]["codec_sha256"] = hashlib.sha256(r["received_codec_bytes"]).hexdigest()
                print(f"spi_byte_us={byte_us:.2f} {name:8} "
                      f"accepted={record[name]['accepted']} "
                      f"lost={r['pcm_lost']} queue={r['pcm_highwater']} "
                      f"samples={r['samples']} codec={r['codec_frames']} "
                      f"RF={r['received']} stack={r['stack_bytes']}B", flush=True)
            # Failed RF sessions have empty/truncated codec output: equality
            # of two such hashes must never be claimed as interoperability.
            if record["baseline"]["accepted"] and record["micro"]["accepted"]:
                record["wire_audio_equal"] = (record["baseline"]["codec_sha256"] == record["micro"]["codec_sha256"])
                assert record["wire_audio_equal"], "micro changed transmitted codec bytes"
            else:
                record["wire_audio_equal"] = None
            data["scenarios"].append(record)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(data, indent=2) + "\n")
    print(f"Saved {a.out}")


if __name__ == "__main__":
    main()
