#!/usr/bin/env python3
"""Reclaim 1024 main-stack bytes for the Scan pack's SURF module scratch.

The default stack+RAM0 image still has an 11776-byte module arena.
An explicitly qualified k6_surf_arena + k6_ram0_stack image has 12800.
Do not silently alter other RAM profiles or duplicate the generated cfg.
"""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORK = HERE / "build/aura-fd6818b-port/src/hal/arena.rs"
BEFORE = """#[cfg(all(not(small_arena),any(not(k6_ram0),k6_ram0_small,k6_ram0_stack)))]
pub const ARENA_BYTES: usize = 11776;"""
AFTER = """#[cfg(all(not(small_arena),any(not(k6_ram0),k6_ram0_small,all(k6_ram0_stack,not(k6_surf_arena)))))]
pub const ARENA_BYTES: usize = 11776;
#[cfg(all(not(small_arena),k6_ram0_stack,k6_surf_arena))]
pub const ARENA_BYTES: usize = 12800;"""

def apply(path=WORK):
    p = Path(path)
    source = p.read_text()
    if source.count(AFTER) == 1:
        return False
    if source.count(BEFORE) != 1 or "k6_surf_arena" in source:
        raise ValueError("Unknown or duplicated generated SURF arena layout")
    p.write_text(source.replace(BEFORE, AFTER, 1))
    return True

if __name__ == "__main__":
    try:
        print("Installed guarded 12800-byte SURF arena" if apply() else
              "Guarded SURF arena already installed")
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc))
