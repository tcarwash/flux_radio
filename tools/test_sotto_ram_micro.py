#!/usr/bin/env python3
"""Offline K6 GP0 module build regression for --ram-micro.

Verifies that the pinned Sotto submodule remains byte-identical, the
original build still works, and an opt-in RAM-micro build has more
scratch headroom. Does NOT run the module or transmit RF.
SPDX-License-Identifier: MIT.
"""
from __future__ import annotations
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import k6_sotto_module as mod


def main() -> None:
    source = ROOT / "sotto" / "c" / "fixed" / "sotto_fx_slim.c"
    before = hashlib.sha256(source.read_bytes()).digest()
    baseline, b_entry = mod.build(host_resources=True, gp0_irq_tx=True)
    micro, m_entry = mod.build(host_resources=True, gp0_irq_tx=True, ram_micro=True)
    after = hashlib.sha256(source.read_bytes()).digest()
    assert before == after, "build must not rewrite pinned Sotto source"
    assert b_entry == m_entry, (b_entry, m_entry)
    assert len(micro) < len(baseline), "size regression"
    base_room = mod.SOTTO_ARENA_BYTES - mod.SOTTO_SCRATCH_RESERVE - len(baseline) - mod.SOTTO_MODULE_OVERHEAD
    micro_room = mod.SOTTO_ARENA_BYTES - mod.SOTTO_SCRATCH_RESERVE - len(micro) - mod.SOTTO_MODULE_OVERHEAD
    base_need = mod.SOTTO_LIVE_SCRATCH_REQUIRED
    micro_need = base_need - mod.SOTTO_MICRO_SCRATCH_SAVED
    assert micro_need < base_need and micro_room > base_room
    assert base_room >= base_need and micro_room >= micro_need
    print(f"PASS: K6 GP0 code {len(baseline)} -> {len(micro)} bytes")
    print(f"PASS: available scratch {base_room} -> {micro_room} bytes")
    print(f"PASS: conservative scratch requirement {base_need} -> {micro_need} bytes")
    print(f"PASS: conservative headroom {base_room - base_need} -> {micro_room - micro_need} bytes")
    print("PASS: pinned Sotto source unchanged, same entry ABI; no hardware access")


if __name__ == "__main__":
    main()
