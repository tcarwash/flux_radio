#!/usr/bin/env python3
"""Exercise real compiled K6 MENU, BAND, and programmable SIDE1 dispatch.

The image runs only on an ephemeral Unicorn K6Board with synthetic SPI.
The test module never accesses RF/PTT, UART, GPIO or physical hardware.
"""
from __future__ import annotations
import argparse
import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tools")]
from k6_user_store_migrate import BASE,END,compact
from k6_install import crc16_xmodem
from k6_api27_profile_gate import verify

def syms(elf):
    result={}
    for line in subprocess.check_output(["llvm-nm","-S","-C",str(elf)],text=True).splitlines():
        fields=line.split(maxsplit=3)
        if len(fields)==4:
            result[fields[-1]]=(int(fields[0],16),int(fields[1],16))
    return result

def run_case(image, elf, module, case):
    from unicorn import UC_HOOK_CODE
    from sim.k6emu.__main__ import K6Board
    spi=bytearray(b"\xff"*(2*1024*1024))
    spi[0xb000:0xb004]=b"AURA"
    # A stale default BAND=9 must not advertise/launch SURF after uninstall.
    spi[BASE:END]=compact({} if case=="band-missing" else {22:module})[0]
    # Simulated existing settings: side1_short=19, band_short=23.
    payload=bytearray(212)
    payload[19]=32 if case=="side1" else 0
    payload[23]=6 if case=="band-scan" else 9
    spi[0x9010:0x9010+212]=payload
    spi[0x9010+212:0x9010+214]=crc16_xmodem(payload).to_bytes(2,"little")
    with tempfile.TemporaryDirectory(prefix="flux-hotkey-k6-") as temp:
        file=Path(temp)/"spi.bin";file.write_bytes(spi)
        with open(os.devnull,"w") as quiet,contextlib.redirect_stdout(quiet):
            board=K6Board(image,spi_image=file,adc_inputs={0:0,1:4095},
                          collect_mmio=False)
            board.run(70_000_000,2048)
            if board.fault or board.powered_off:
                raise RuntimeError(f"{case}: boot failed {board.fault}")
            table=syms(elf)
            def addr(fragment):
                hits=[v[0]&~1 for k,v in table.items() if fragment in k]
                if len(hits)!=1:raise RuntimeError(f"symbol {fragment}: {hits}")
                return hits[0]
            counts={"run":0,"surf":0,"scan":0,"native":0,"side":0}
            for key,fragment in (("run","km_run_on_stack"),("surf","::host_dispatch_module"),
                                 ("scan","app::scan::enter"),("native","app::keyfn::invoke"),
                                 ("side","::key_module_run")):
                target=addr(fragment)
                def callback(uc,address,size,user,key=key):
                    counts[key]+=1
                board.uc.hook_add(UC_HOOK_CODE,callback,begin=target,end=target)
            marker=len(board.uart_tx)
            def advance(cycles):
                board.run(cycles,2048)
                if board.fault or board.powered_off:
                    raise RuntimeError(f"{case}: CPU stopped {board.fault}")
            def tap(key):
                board.press_key(key,True);advance(4_000_000)
                board.press_key(key,False);advance(7_000_000)
            if case=="menu":
                tap("MENU")
                # The opt-in native Inbox inserts a row before CATALOG.
                # Follow the actual linked image, not a hard-coded menu index.
                inbox_linked = "k6_inbox_status" in table
                for _ in range(2 + int(inbox_linked)):tap("DOWN")
                tap("MENU") # CATALOG
                advance(8_000_000)
                tap("DOWN") # second row: installed SURF
                tap("MENU")
            else:
                tap("SIDE1" if case=="side1" else "BAND")
            for _ in range(24):
                advance(3_000_000)
                if b"K6 MOD ret=73 " in board.uart_tx[marker:]:break
            out=bytes(board.uart_tx[marker:])
            if case=="band-scan":
                if counts["scan"]<1 or counts["surf"] or counts["run"]:
                    raise RuntimeError(f"{case}: wrong native assignment dispatch: {counts} {out[-200:]!r}")
            elif case=="band-missing":
                if counts["surf"] or counts["run"] or counts["side"] or counts["scan"]:
                    raise RuntimeError(f"{case}: absent SURF was dispatched: {counts} {out[-200:]!r}")
            else:
                if counts["run"]!=1 or b"K6 MOD ret=73 " not in out:
                    raise RuntimeError(f"{case}: module not executed: {counts} {out[-500:]!r}")
                if case=="band-default" and counts["surf"]<1:
                    raise RuntimeError(f"{case}: legacy SURF shortcut not invoked")
                if case=="side1" and counts["side"]<1:
                    raise RuntimeError(f"{case}: registered action key not dispatched")
            if spi!=board.flash_data:
                raise RuntimeError(f"{case}: virtual SPI was modified")
            return {"case":case,"passed":True,"counts":counts,
                    "module_return":73 if case not in ("band-scan","band-missing") else None,
                    "virtual_spi_unchanged":True}

def exercise(image,elf):
    from modem import k6mod
    gate=verify(elf,image)
    with tempfile.TemporaryDirectory() as td:
        rebuilt=Path(td)/"rebuild.bin"
        subprocess.run(["llvm-objcopy","-O","binary",str(elf),str(rebuilt)],check=True)
        if rebuilt.read_bytes()!=image.read_bytes():
            raise ValueError("ELF and binary differ")
    code,entry=k6mod.build(str(ROOT/"c/k6/mod/hotkey_probe.c"))
    module=k6mod.image(code,entry,0x6B60002A,None,level=6,lib=22)
    cases=[run_case(image,elf,module,case) for case in
           ("band-default","band-scan","side1","menu","band-missing")]
    return {"passed":True,"cases":cases,"gate":gate,
            "no_physical_hardware":True,"no_radio_tx":True}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("image",type=Path);p.add_argument("elf",type=Path)
    a=p.parse_args()
    print(json.dumps(exercise(a.image,a.elf),indent=2))
