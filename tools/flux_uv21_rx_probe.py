#!/usr/bin/env python3
"""Observe UV-21 receive *diagnostics*, not PCM or IF samples.

The radio's PA0 is a stock VOX analogue input, which is not proven to
carry receive audio. REG6F/REG0B are chipset diagnostics, not validated
decoder inputs. No tuning, TX, speaker, bootloader or NOR operations.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import re

MODEL = "uv21-raw-rx-evidence-v1"
PORT_PREFIX = "/dev/serial/by-id/"
STATUS = "rxp status adc0=vox adc1=battery"
WARN = "rxp no_pcm=1 no_if=1 no_tone=1"
FIELDS = ("adc0_vox", "reg6f_raw", "reg0b_raw", "rssi_raw")
RECORD = re.compile(r"^rxp (adc0_vox|reg6f_raw|reg0b_raw|rssi_raw) lo=(\d+) hi=(\d+) changes=(\d+)$")
TIMING = re.compile(r"^rxp timing elapsed100us=(\d+)$")


def parse_lines(lines: list[str], label: str) -> dict:
    """Parse complete bounded radio evidence, never infer audio."""
    if not re.fullmatch(r"[A-Za-z0-9 _.-]{1,60}", label):
        raise ValueError("label must be 1-60 plain characters")
    if "rxp n=32 us_nominal=2000 clock=poll" not in lines:
        raise ValueError("missing expected poll/cadence acknowledgement")
    if "rxp status samples=NOT_AUDIO" not in lines:
        raise ValueError("missing explicit unsupported-audio acknowledgement")
    elapsed = [int(m.group(1)) for line in lines
               if (m := TIMING.fullmatch(line))]
    if len(elapsed) != 1 or not 1 <= elapsed[0] <= 100000:
        raise ValueError("missing or implausible measured poll duration")
    found: dict[str, dict] = {}
    for line in lines:
        m = RECORD.fullmatch(line)
        if not m:
            if line.startswith("rxp bad"):
                raise ValueError(line)
            continue
        name, lo, hi, changes = m.groups()
        values = (int(lo), int(hi), int(changes))
        if name in found or not (0 <= values[0] <= values[1] <= 65535
                                 and 0 <= values[2] < 32):
            raise ValueError("duplicate or invalid acquisition evidence")
        found[name] = dict(lo=values[0], hi=values[1], changes=values[2])
    if set(found) != set(FIELDS):
        raise ValueError("incomplete UV-21 evidence response")
    return {
        "schema": 1, "kind": MODEL, "label": label, "source": "candidate-observation",
        "samples_per_channel": 32, "nominal_poll_us": 2000,
        "elapsed_poll_us": elapsed[0]*100,
        "timestamp_quality": "unverified-host-poll", "pcm_available": False,
        "if_available": False, "tone_input_validated": False,
        "rf_tuning_performed": False, "radio_flash_written": False,
        "observations": found,
    }


def observe(port: str, snapshot: bool, label: str, timeout: float = 2.0) -> dict | str:
    if not isinstance(port, str) or not port.startswith(PORT_PREFIX) or "/" in port[len(PORT_PREFIX):]:
        raise ValueError("use an explicitly verified /dev/serial/by-id/<cable> path")
    try:
        import serial
    except ImportError as exc:
        raise RuntimeError("pyserial required only for --apply") from exc
    cable = serial.Serial(port=None, baudrate=115200, timeout=timeout,
                          write_timeout=timeout)
    cable.port = port
    # K-plug UART cables must never get an automatic RTS/DTR key pulse.
    cable.rts = False
    cable.dtr = False
    try:
        cable.open()
        cable.reset_input_buffer()

        def command(line: str, final: str) -> list[str]:
            cable.write((line + "\n").encode("ascii"))
            cable.flush()
            got = []
            # One response is not enough: status and observations are multiline.
            for _ in range(16):
                raw = cable.readline()
                if not raw:
                    raise TimeoutError("no complete UV-21 diagnostic response")
                reply = raw.decode("ascii", "replace").strip()
                if reply.startswith("rxp bad"):
                    raise RuntimeError("UV-21 rejected probe: " + reply)
                if reply.startswith("rxp "):
                    got.append(reply)
                    if reply == final:
                        return got
            raise RuntimeError("UV-21 diagnostic exceeded 16 response lines")

        status = command("rxp ?", WARN)
        if STATUS not in status or WARN not in status:
            raise RuntimeError("radio did not identify the safe Flux RX probe")
        if not snapshot:
            return "\n".join(status)
        evidence = command("rxp snap", "rxp status samples=NOT_AUDIO")
        return parse_lines(evidence, label)
    finally:
        cable.close()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply", action="store_true",
                   help="send read-only probe commands to an explicitly verified UV-21")
    p.add_argument("--port", help="verified /dev/serial/by-id/... cable (never an inferred ttyUSB number)")
    p.add_argument("--snap", action="store_true",
                   help="obtain 32 bounded, uncalibrated diagnostic observations")
    p.add_argument("--label", default="unlabeled",
                   help="plain observation label (e.g. noise, known-rf-carrier)")
    p.add_argument("--output", type=Path, help="new JSON report (never overwrites existing files)")
    args = p.parse_args(argv)
    if args.apply != (args.port is not None):
        p.error("--apply and an explicit --port are required together")
    if args.output and (not args.apply or not args.snap):
        p.error("--output requires --apply --snap")
    if args.output and args.output.exists():
        p.error("--output already exists; refusing to replace bench evidence")
    if not args.apply:
        print("DRY RUN: rxp ?")
        if args.snap:
            print("DRY RUN: rxp snap (32 polls on native VOX ADC0/BK diagnostics)")
        print("NO AUDIO OR IF CAPTURE CLAIM. No cable opened, no radio changed.")
        return 0
    result = observe(args.port, args.snap, args.label)
    if args.output:
        # No silent replacement of bench evidence.
        with args.output.open("x", encoding="utf-8") as f:
            json.dump(result, f, indent=2, sort_keys=True)
            f.write("\n")
    print(json.dumps(result, indent=2, sort_keys=True) if isinstance(result, dict) else result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
