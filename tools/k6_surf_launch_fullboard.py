#!/usr/bin/env python3
"""Launch the *real packaged SURF module* in the linked K6 firmware emulator.

Uses virtual KUL2 SPI and synthetic FD6818/keys, never hardware or RF TX.
A hotkey-only one-shot fixture is insufficient: SURF's 1,836-byte scratch
state must fit the *actual* linked firmware's scratch allocator.
"""
from __future__ import annotations
import argparse
import contextlib
import json
import os
import tempfile
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tools")]
from k6_user_store_migrate import BASE,END,compact
from k6_install import crc16_xmodem
from modem import k6mod

def exercise(image:Path,module:Path):
    from sim.k6emu.__main__ import K6Board
    code=module.read_bytes()
    if k6mod.module_name(code)!="SURF" or k6mod.bin_entry(code)!=24:
        raise ValueError("Expected exact action-registered, named SURF module")
    packet=k6mod.image(code,24,0x6b600077,None,level=16,lib=22)
    spi=bytearray(b"\xff"*(2*1024*1024))
    spi[0xb000:0xb004]=b"AURA"
    spi[BASE:END]=compact({22:packet})[0]
    payload=bytearray(212)
    payload[23]=9 # legacy BAND / SEARCH / SURF shortcut
    spi[0x9010:0x9010+212]=payload
    spi[0x9010+212:0x9010+214]=crc16_xmodem(payload).to_bytes(2,"little")
    with tempfile.TemporaryDirectory(prefix="flux-surf-boot-") as tmp:
        path=Path(tmp)/"spi.bin"; path.write_bytes(spi)
        with open(os.devnull,"w") as quiet,contextlib.redirect_stdout(quiet):
            board=K6Board(image,spi_image=path,adc_inputs={0:0,1:4095},collect_mmio=False)
            def advance(cycles):
                board.run(cycles,2048)
                if board.fault or board.powered_off:
                    raise RuntimeError(f"Emulated radio halted: {board.fault}")
            advance(70_000_000)
            start=len(board.uart_tx)
            board.press_key("BAND",True);advance(4_000_000)
            board.press_key("BAND",False);advance(7_000_000)
            for _ in range(32):
                if (b"surf screen ready" in board.uart_tx[start:] or
                    b"K6 MOD ret=-4" in board.uart_tx[start:]):
                    break
                advance(4_000_000)
        log=bytes(board.uart_tx[start:])
        if b"surf screen ready" not in log:
            raise RuntimeError("SURF did not draw its first screen; UART: "+repr(log[-1600:]))
        if b"K6 MOD ret=-4" in log:
            raise RuntimeError("SURF ran out of scratch memory")
        if board.flash_data!=spi:
            raise RuntimeError("SURF mutated virtual SPI flash")
        return {
            "passed":True,"surf_initial_draw":True,"scratch_allocation_ok":True,
            "module_code_bytes":len(code),"virtual_spi_unchanged":True,
            "physical_hardware":False,"rf_tx":False,
            "uart_tail":log[-500:].decode("utf-8","replace"),
        }

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("image",type=Path);p.add_argument("module",type=Path)
    a=p.parse_args()
    print(json.dumps(exercise(a.image,a.module),indent=2))
