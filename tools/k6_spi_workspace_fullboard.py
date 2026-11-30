#!/usr/bin/env python3
"""Compiled Cortex-M0 API32 SPI-workspace smoke, virtual NOR only.

Tests blank-sector first-use and collision refusal with a real action32
module, compiler output, signed K6RS trailer, and linked firmware handlers.
Never opens a real serial port or transmits RF.
"""
from __future__ import annotations
import argparse
import contextlib
import json
import os
from pathlib import Path
import tempfile
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tools")]
from modem import k6mod
from k6_module_resources import attach, requirements_from_source
from k6_user_store_migrate import BASE,END,compact
from k6_install import crc16_xmodem, auto_marker
from k6_build_identity import image_build_id

PROBE=r'''
#include "k6_mod.h"
#define K6_MODULE_LEVEL 32
#define K6_MODULE_RAM_SCRATCH 64
#define K6_MODULE_SPI_WORKSPACE 64
K6_MODULE_NAME("SURF");
K6_ACTION(32);
int k6_main(const k6_api_t *api){
    if(api->level != 32) {api->say("WS BAD API");return -1;}
    unsigned n=0;
    unsigned char *s=api->scratch(&n);
    if(!s || n<64){api->say("WS BAD RAM");return -2;}
    for(unsigned i=0;i<16;i++)s[i]=(unsigned char)(0xA0+i);
    if(api->workspace_open(64)){api->say("WS REFUSED");return -3;}
    if(api->workspace_write(0,s,16)){api->say("WS WRITE BAD");return -4;}
    if(api->workspace_read(0,s+16,16)){api->say("WS READ BAD");return -5;}
    for(unsigned i=0;i<16;i++)if(s[16+i]!=s[i]){api->say("WS DIFF");return -6;}
    if(api->workspace_write(0,s,1)==0){api->say("WS REWRITE");return -7;}
    if(api->workspace_read(63,s+32,2)==0){api->say("WS OOB");return -8;}
    api->workspace_close();
    if(api->workspace_open(64)==0){api->say("WS DOUBLE OPEN");return -9;}
    api->say("WS PASS");
    return 0;
}
'''

def run_image(firmware:Path, *, state="blank"):
    assert state in ("blank", "occupied", "hidden", "recycle", "auto")
    from sim.k6emu.__main__ import K6Board
    with tempfile.TemporaryDirectory(prefix="flux-ws-api32-") as d:
        root=Path(d)
        src=root/"probe.c"
        src.write_text(PROBE)
        raw,entry=k6mod.build(str(src))
        assert entry == k6mod.bin_entry(raw) == 24
        req=requirements_from_source(src)
        code=attach(raw,req)
        packet=k6mod.image(code+(auto_marker("org.test.wsprobe") if state=="auto" else b""),
                           entry,0x6b600077,None,level=32,lib=22)
        spi=bytearray(b"\xff"*(2*1024*1024))
        spi[0xb000:0xb004]=b"AURA"
        spi[BASE:END]=compact({22:packet})[0]
        settings=bytearray(212)
        settings[23]=9
        spi[0x9010:0x9010+len(settings)]=settings
        spi[0x9010+len(settings):0x9010+len(settings)+2]=crc16_xmodem(settings).to_bytes(2,"little")
        if state=="occupied":
            spi[0x1ff000:0x1ff010]=b"KSD1LEGACY-PAGE!"
        elif state=="hidden":
            spi[0x1ff010:0x1ff018]=b"OLD-PAGE"
        elif state=="recycle":
            from_build=bytes.fromhex(image_build_id(firmware.read_bytes()))
            spi[0x1ff000:0x1ff010]=b"K6WS"+bytes([1,0,0,0])+from_build
            spi[0x1ff010:0x1ff020]=b"PREVIOUS-WORKSPC"
        original=bytes(spi)
        path=root/"spi.bin"
        path.write_bytes(spi)
        with open(os.devnull,"w") as quiet,contextlib.redirect_stdout(quiet):
            board=K6Board(firmware,spi_image=path,
                          adc_inputs={0:0,1:4095},collect_mmio=False)
            def advance(cycles):
                board.run(cycles,2048)
                if board.fault or board.powered_off:
                    raise RuntimeError("Emulator halted: "+str(board.fault))
            advance(70_000_000)
            start=len(board.uart_tx)
            board.press_key("BAND",True)
            advance(4_000_000)
            board.press_key("BAND",False)
            advance(8_000_000)
            for _ in range(36):
                if b"WS PASS" in board.uart_tx[start:] or b"WS REFUSED" in board.uart_tx[start:]:
                    break
                advance(4_000_000)
        logs=bytes(board.uart_tx[start:])
        refused=state in ("occupied", "hidden")
        expected=b"WS REFUSED" if refused else b"WS PASS"
        if expected not in logs:
            raise RuntimeError("Missing expected marker "+repr(expected)+": "+repr(logs[-2000:]))
        changes=[i for i,(a,b) in enumerate(zip(original,board.flash_data)) if a!=b]
        if refused:
            assert not changes,("Collision modified SPI",changes[:10])
        else:
            assert changes and all(0x1ff000<=i<0x200000 for i in changes)
            assert board.flash_data[0x1ff000:0x1ff004]==b"K6WS"
            assert board.flash_data[0x1ff010:0x1ff020]==bytes(range(0xA0,0xB0))
        return dict(passed=True,state=state,code_bytes=len(code),entry=entry,
                    spi_modified_bytes=len(changes),logs=logs[-650:].decode("utf-8","replace"),
                    physical_hardware=False,physical_rf=False)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("firmware",type=Path)
    a=p.parse_args()
    results=[run_image(a.firmware,state=state) for state in
             ("blank","occupied","hidden","recycle","auto")]
    print(json.dumps(results,indent=2))

if __name__=="__main__":
    main()
