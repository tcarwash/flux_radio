#!/usr/bin/env python3
"""Default-OFF GP0 mic PGA test-only compact module arena (generated Aura only).

The 12,800B arena is an existing Flux size already used by SURF.
We move the non-GP0, 352B UART RX ring from RAM0 to ordinary SRAM to
increase static headroom in RAM0; the arena contraction more than offsets
its main-SRAM cost and provides >=4KiB reserved main stack.

No GP0 ISR, PTT logic, SPI, codec, VFO, memory data or API structure changed.
Abort on source drift; never patch the original Aura source or installed K6.
"""
from pathlib import Path

ROOT=Path(__file__).parent/"build"/"aura-fd6818b-port"

def exact_replace(path:str,old:str,new:str)->None:
    f=ROOT/path
    s=f.read_text()
    if s.count(new)==1:return
    if s.count(old)!=1:
        raise SystemExit(f"Refusing ambiguous compact PGA overlay in {f}: old count {s.count(old)}")
    f.write_text(s.replace(old,new,1))

exact_replace("src/hal/arena.rs",
    '#[cfg(all(not(small_arena),k6_ram0,not(k6_ram0_small),not(k6_ram0_stack)))]\n'
    'pub const ARENA_BYTES: usize = 14976;',
    '#[cfg(all(not(small_arena),k6_ram0,not(k6_ram0_small),not(k6_ram0_stack),not(k6_gp0_pga_compact_arena)))]\n'
    'pub const ARENA_BYTES: usize = 14976;\n'
    '#[cfg(all(not(small_arena),k6_ram0,not(k6_ram0_small),not(k6_ram0_stack),k6_gp0_pga_compact_arena))]\n'
    'pub const ARENA_BYTES: usize = 12800;')

exact_replace("src/hal/uart.rs",
    '#[cfg_attr(k6_ram0, link_section = ".ram0")]\nstatic RX_RING:',
    '#[cfg_attr(all(k6_ram0,not(k6_gp0_pga_compact_arena)), link_section = ".ram0")]\nstatic RX_RING:')

print("Installed default-off generated-only GP0 PGA compact arena / UART ring layout.")
