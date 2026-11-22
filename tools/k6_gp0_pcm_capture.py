#!/usr/bin/env python3
"""EXPERIMENTAL receive-only GP0 DMA-to-PCM K6 RAM capture.

Requires an operator-attended test and --acknowledge-experimental-hardware.
Does not flash, transmit, retune, or restart a radio. The K6 module uses
GP0/DMA/TIM17 and returns a complete bounded sample window only when no
raw-ring continuity fault was detected. Never retry an uncertain RAM job.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from types import SimpleNamespace

from k6_install import k6mod, Serials, open_port
from k6_live import LiveLink
from k6_port_lock import serial_lock
from k6_gp0_pcm import export_capture
from k6_pa11_d74_trigger import ready, tone_profile

import numpy as np


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="/dev/ttyUSB0")
    parser.add_argument("--expected-hz", type=int, default=144390000)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--acknowledge-experimental-hardware",
                        action="store_true",
                        help="confirm the experimental GP0/DMA RAM module is appropriate")
    args=parser.parse_args(argv)
    if not args.acknowledge_experimental_hardware:
        parser.error("explicit hardware acknowledgement required")
    if args.expected_hz < 100000000 or args.expected_hz > 500000000:
        parser.error("invalid expected RX frequency")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    stem=args.out_dir/"gp0-pcm-01"
    raw=stem.with_suffix(".json")
    outputs=[raw,stem.with_suffix(".npz"),stem.with_suffix(".wav"),
             stem.with_suffix(".meta.json"),
             args.out_dir/"gp0-pcm-01-decode.json"]
    if any(x.exists() for x in outputs):
        parser.error("refusing to overwrite any existing GP0 capture artifact")
    src=Path(__file__).resolve().parents[1]/"c/k6/mod/gp0pcm_rx.c"
    code,entry=k6mod.build(str(src))
    if k6mod.source_level(str(src))!=2 or len(code)+24>4096:
        raise RuntimeError("experimental GP0 image does not fit RAM envelope")
    with serial_lock(args.port),open_port(SimpleNamespace(port=args.port)) as port:
        link=LiveLink(port,timeout=1.5)
        flags=set(link.capabilities()["features"])
        caps=link.module_capabilities()
        if "ram_run" not in flags or not caps.get("cable_only"):
            raise RuntimeError("requires compatible cable-only RAM-run firmware")
        ready(link.status(),args.expected_hz)
        serials=Serials()
        serials.advance_after(link.serial_watermark())
        serial=serials.next()
        envelope=k6mod.image(code,entry,serial,None,level=2)
        print("GP0 RX-only RAM capture: wait for 'gp0wait armed' before "
              "sending an attended manual beacon",flush=True)
        result=link.run_ram(envelope,timeout=60,
             on_report=lambda line:print("K6 "+line,flush=True)
             if line.startswith("gp0wait ") else None)
        if not result["returned"] or result["result"] not in (4096,6144):
            raise RuntimeError(
                f"GP0 capture failed; do not retry an uncertain job: {result}")
        state=link.status()
        ready(state,args.expected_hz)
    # Only a completed result is archived and decoded.
    with raw.open("x",encoding="utf-8") as out:
        json.dump(result,out,indent=2);out.write("\n")
    meta=export_capture(raw,stem)
    with np.load(stem.with_suffix(".npz")) as d:
        analysis=tone_profile(d["samples"],float(d["measured_sample_rate_hz"]))
    report=dict(capture=meta,analysis=analysis,
                receive_only=True,hardware_continuous_capture_verified=False)
    path=args.out_dir/"gp0-pcm-01-decode.json"
    with path.open("x",encoding="utf-8") as out:
        json.dump(report,out,indent=2);out.write("\n")
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    main()
