#!/usr/bin/env python3
"""Fail-closed linked ELF gate for the experimental shared C/Rust API27 owner.

Checks actual symbol ownership, all six linked mailbox callbacks, RAM0,
main stack, module arena and flash limits. This is not a worst-case runtime
stack proof. No firmware changes, radio I/O, TX or SPI writes.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess

from k6_ram0_audit import audit

FLASH_LIMIT = 122880
MIN_RAM0_FREE = 256
MIN_STACK_RESERVATION = 4096
SHARED_BYTES = 976
MAILBOX_CALLBACKS = (
    "mod_mb_stage_packet", "mod_mb_poll_result", "mod_mb_take_rx",
    "mod_mb_claim_packet", "mod_mb_complete_packet", "mod_mb_publish_rx",
)


def verify_symbols(nm: str, layout: dict, flash_bytes: int) -> dict:
    symbols = {}
    for line in nm.splitlines():
        p = line.split()
        if len(p) == 4:
            try:
                addr, size = int(p[0], 16), int(p[1], 16)
            except ValueError:
                continue
            symbols.setdefault(p[-1], []).append((addr, size, p[2]))
    def unique(name):
        matches = symbols.get(name, [])
        if len(matches) != 1:
            raise ValueError(f"Expected exactly one {name}, got {len(matches)}")
        return matches[0]
    addr, size, kind = unique("K6_SHARED_RESIDENT")
    floor = unique("__euninit")[0]
    stack_top = unique("_stack_start")[0]
    if size != SHARED_BYTES or kind.upper() not in ("B", "D"):
        raise ValueError("Shared resident symbol has wrong size or section")
    if not (0x20001028 <= addr and addr + size <= floor <= stack_top <= 0x20005ff0):
        raise ValueError("Shared object overlaps main stack or is outside main SRAM")
    if any(name.endswith("K6MB_BUS") for name in symbols):
        raise ValueError("A second Rust/C K6MB_BUS was linked")
    missing = [callback for callback in MAILBOX_CALLBACKS
               if not any(name.endswith(callback) for name in symbols)]
    if missing:
        raise ValueError(f"API27 callbacks missing: {', '.join(missing)}")
    if layout["arena_bytes"] not in (11776, 12800):
        raise ValueError("Module arena changed")
    if layout["ram0_free"] < MIN_RAM0_FREE:
        raise ValueError("RAM0 reserve breached")
    if layout["stack_reservation"] < MIN_STACK_RESERVATION:
        raise ValueError("Insufficient linked stack reservation")
    if layout["stack_reservation"] != stack_top - floor:
        raise ValueError("Inconsistent stack symbols")
    if not (0 < flash_bytes <= FLASH_LIMIT):
        raise ValueError("Application image exceeds flash limit")
    return {
        "allowed": True, "resident_address": hex(addr),
        "resident_bytes": size, "mailbox_bytes": 708,
        "mailbox_owner_count": 1, "api27_callbacks": len(MAILBOX_CALLBACKS),
        "flash_bytes": flash_bytes, "flash_free": FLASH_LIMIT - flash_bytes,
        "layout": layout,
        "runtime_stack_qualified": False,
    }


def verify(elf: Path, image: Path) -> dict:
    nm = subprocess.check_output(["llvm-nm", "-S", str(elf)], text=True)
    return verify_symbols(nm, audit(str(elf), "stack"), image.stat().st_size)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("elf", type=Path)
    p.add_argument("image", type=Path)
    args = p.parse_args()
    try:
        result = verify(args.elf, args.image)
    except (ValueError, AssertionError, OSError, subprocess.CalledProcessError) as exc:
        print(json.dumps({"allowed": False, "error": str(exc)}, indent=2))
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
