#!/usr/bin/env python3
"""Verify exactly one API27 mailbox owner in an exact linked Flux K6 image.

The ordinary host owns a 708-byte Rust K6MB_BUS. Native Inbox deliberately
replaces it with the 976-byte C K6_SHARED_RESIDENT. Never infer the owner from
a builder flag, and never allow both owners or an unbounded memory layout.
This is an offline linker/size gate, not hardware qualification.
"""
from __future__ import annotations

from pathlib import Path
import subprocess

from k6_ram0_audit import audit as ram0_audit
from k6_shared_api27_link_gate import (
    verify as verify_shared,
    MAILBOX_CALLBACKS, FLASH_LIMIT, MIN_RAM0_FREE,
    MIN_STACK_RESERVATION,
)

RUST_BUS_BYTES = 708


def verify(elf: Path, image: Path, *, expected_owner: str | None = None) -> dict:
    """Verify Rust or C ownership. expected_owner must be explicit for releases."""
    if expected_owner not in (None, "rust", "c"):
        raise ValueError("Unsupported API27 owner")
    elf, image = Path(elf), Path(image)
    nm = subprocess.check_output(["llvm-nm", "-S", str(elf)], text=True)
    symbols = {}
    for row in nm.splitlines():
        parts = row.split()
        if len(parts) != 4:
            continue
        try:
            address, size = int(parts[0], 16), int(parts[1], 16)
        except ValueError:
            continue
        symbols.setdefault(parts[-1], []).append((address, size, parts[2]))
    c_owner = symbols.get("K6_SHARED_RESIDENT", [])
    rust_owner = [(name, rows) for name, rows in symbols.items()
                  if name.endswith("K6MB_BUS")]
    if c_owner and rust_owner:
        raise ValueError("Both C and Rust API27 mailbox owners linked")
    if expected_owner == "c" and not c_owner:
        raise ValueError("Required C API27 resident absent")
    if expected_owner == "rust" and not rust_owner:
        raise ValueError("Required Rust API27 mailbox absent")
    if c_owner:
        # Existing strict check includes all callback/layout/overlap predicates.
        result = verify_shared(elf, image)
        result["owner"] = "c"
        return result
    if len(rust_owner) != 1 or len(rust_owner[0][1]) != 1:
        raise ValueError("Expected exactly one Rust K6MB_BUS")
    address, size, section = rust_owner[0][1][0]
    if size != RUST_BUS_BYTES or section.upper() not in ("B", "D"):
        raise ValueError("Rust mailbox size/section differs from 708-byte ABI")
    if any(not any(name.endswith(callback) for name in symbols)
           for callback in MAILBOX_CALLBACKS):
        raise ValueError("API27 mailbox callbacks missing")
    layout = ram0_audit(str(elf), "stack")
    if layout["arena_bytes"] not in (11776, 12800) or layout["ram0_free"] < MIN_RAM0_FREE or (
        layout["stack_reservation"] < MIN_STACK_RESERVATION
    ):
        raise ValueError("Module arena, RAM0 or stack reserve changed")
    def unique(name):
        rows = symbols.get(name, [])
        if len(rows) != 1:
            raise ValueError(f"Missing or ambiguous stack symbol: {name}")
        return rows[0][0]
    floor, top = unique("__euninit"), unique("_stack_start")
    arena = int(layout["arena_base"], 16)
    if top - floor != layout["stack_reservation"]:
        raise ValueError("Stack symbols and reservation disagree")
    if not (0x20000100 <= address and address + size <= 0x20005ff0):
        raise ValueError("Rust mailbox outside valid SRAM")
    if address < arena + layout["arena_bytes"] and address + size > arena:
        raise ValueError("Rust mailbox overlaps module arena")
    if address < top and address + size > floor:
        raise ValueError("Rust mailbox overlaps reserved main stack")
    flash = image.stat().st_size
    if not 0 < flash <= FLASH_LIMIT:
        raise ValueError("Application exceeds flash limit")
    return {
        "allowed": True, "owner": "rust", "mailbox_owner_count": 1,
        "resident_bytes": RUST_BUS_BYTES, "mailbox_bytes": RUST_BUS_BYTES,
        "api27_callbacks": len(MAILBOX_CALLBACKS),
        "flash_bytes": flash, "flash_free": FLASH_LIMIT - flash,
        "layout": layout, "runtime_stack_qualified": False,
    }
