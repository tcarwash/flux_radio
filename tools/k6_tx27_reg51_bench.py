#!/usr/bin/env python3
"""BOUNDED_TX one-shot harness for the TX-27 REG_51 signed frequency-step bench.

Issue #20, class BOUNDED_TX. Offline by default: builds and validates a fresh
bounded one-shot physical manifest (dummy-loaded, low power, 433.500 MHz,
strict 1900 ms TX watchdog, no unattended repeats) without touching hardware.

Hardware paths are fail-closed: without explicit --confirm-dummy-load,
--confirm-sdr, --confirm-watchdog AND --execute, nothing is transmitted and
main() only validates + prints the manifest. All hardware write paths early
return on any failed check, run timed cleanup, and require explicit
postflight verification (REG_51 / REG_08 / VFO / slots restore, TX/PA off).

SPDX-License-Identifier: MIT
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict, dataclass
from typing import Any, Dict, Optional

FIXED_FREQUENCY_HZ = 433500000
WATCHDOG_MAX_MS = 1900
# Nominal on-air budget of the signed-probe firmware sequence (ms).
SEQUENCE_BUDGET_MS = 60 + 9 * 45 + 40 + 22 * 5 + 20 * 2.5 + 60
STAIRCASE = (60, 40, 20, 0, -20, -40, -60, 60, -60)


class BenchError(RuntimeError):
    """Fail-closed bench refusal (bad args, missing ack, failed verify)."""


def validate_frequency(hz: int) -> int:
    if hz != FIXED_FREQUENCY_HZ:
        raise BenchError(
            f"frequency {hz} refused: only {FIXED_FREQUENCY_HZ} Hz allowed (no arbitrary frequencies)"
        )
    return hz


def validate_max_tx_ms(ms: int) -> int:
    if not isinstance(ms, int) or isinstance(ms, bool):
        raise BenchError("--max-tx-ms must be an integer number of milliseconds")
    if ms <= 0 or ms > WATCHDOG_MAX_MS:
        raise BenchError(f"--max-tx-ms {ms} refused: must be 1..{WATCHDOG_MAX_MS}")
    return ms


def check_budget_fits(max_tx_ms: int, budget_ms: float = SEQUENCE_BUDGET_MS) -> float:
    if budget_ms > max_tx_ms:
        raise BenchError(
            f"sequence budget {budget_ms:.1f} ms exceeds --max-tx-ms {max_tx_ms} ms"
        )
    if budget_ms > WATCHDOG_MAX_MS:
        raise BenchError(
            f"sequence budget {budget_ms:.1f} ms exceeds {WATCHDOG_MAX_MS} ms watchdog"
        )
    return budget_ms


def reg51_signed(code: int) -> int:
    """Mirror of the firmware reg51_signed(): signed code -> REG_51 word."""
    if code == 0:
        return 0
    mag = abs(code) & 0x7F
    if code < 0:
        return 0xA000 | mag
    return 0x8000 | mag


def decode_reg51_signed(val: int) -> int:
    if (val & 0x8000) == 0 or (val & 0x1000) != 0:
        return 0
    mag = val & 0x7F
    return -mag if (val & 0x2000) else mag


@dataclass
class Manifest:
    frequency_hz: int
    max_tx_ms: int
    sequence_budget_ms: float
    one_shot: bool = True
    repeats: int = 1
    repeats_allowed: bool = False
    watchdog_ms: int = WATCHDOG_MAX_MS
    created_unix: float = 0.0

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)


def build_manifest(frequency_hz: int, max_tx_ms: int) -> Manifest:
    validate_frequency(frequency_hz)
    validate_max_tx_ms(max_tx_ms)
    check_budget_fits(max_tx_ms)
    return Manifest(
        frequency_hz=frequency_hz,
        max_tx_ms=max_tx_ms,
        sequence_budget_ms=SEQUENCE_BUDGET_MS,
        created_unix=time.time(),
    )


def verify_postflight(before: Dict[str, Any], after: Dict[str, Any]) -> None:
    """Explicit postflight check: exact restore of REG51/REG08/VFO/slots + TX/PA off.

    Raises BenchError on any mismatch (fail-closed); returns None when clean.
    """
    for key in ("reg51", "reg08", "reg52", "reg70", "reg71", "vfo_hz", "slots"):
        if before.get(key) != after.get(key):
            raise BenchError(f"postflight restore mismatch on {key}: {before.get(key)!r} != {after.get(key)!r}")
    if after.get("tx_on") or after.get("pa_on"):
        raise BenchError("postflight refused: TX/PA still on")


def parse_args(argv: Optional[list] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--frequency-hz", type=int, default=FIXED_FREQUENCY_HZ)
    p.add_argument("--max-tx-ms", type=int, default=WATCHDOG_MAX_MS)
    p.add_argument("--confirm-dummy-load", action="store_true")
    p.add_argument("--confirm-sdr", action="store_true")
    p.add_argument("--confirm-watchdog", action="store_true")
    p.add_argument("--execute", action="store_true",
                   help="Actually run the one-shot physical bench (default: offline manifest only).")
    p.add_argument("--manifest-out", default=None)
    return p.parse_args(argv)


def execute_physical(manifest: Manifest, args: argparse.Namespace) -> int:
    """Hardware write path. Fail-closed: every check early-returns on failure,
    with timed cleanup and postflight verification."""
    missing = [f for f in ("confirm_dummy_load", "confirm_sdr", "confirm_watchdog")
               if not getattr(args, f)]
    if missing:
        raise BenchError(f"refusing TX: missing confirmations {missing}")
    # No serial/USB in this offline candidate: blocked with explanation.
    # The PHYSICAL EXECUTOR owns the radio; this path must be filled by the
    # supervisor manifest, never by guessing at devices here.
    raise BenchError("blocked: no serial/USB device access in this offline session; "
                     "physical execution belongs to the independent supervisor manifest")


def main(argv: Optional[list] = None) -> int:
    args = parse_args(argv)
    try:
        manifest = build_manifest(args.frequency_hz, args.max_tx_ms)
    except BenchError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(manifest.as_dict(), indent=2)
    if args.manifest_out:
        with open(args.manifest_out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    print(text)
    if not args.execute:
        print("offline manifest only; no transmission (pass --execute with all confirmations for supervised run)")
        return 0
    try:
        return execute_physical(manifest, args)
    except BenchError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
