#!/usr/bin/env python3
"""Full-board virtual K6 proof of factory VFO unread indicator.

Compares the same linked firmware with one true resident low-battery event
versus a healthy battery. Checks actual 128x64 LCD pixels, not merely a
Rust/C function symbol. No physical radio, GPIO, RF, SPI or serial writes.
"""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tools")]
from k6_shared_api27_link_gate import verify
from k6_user_store_migrate import compact,BASE,END


def exercise(image:Path,elf:Path) -> dict:
    from unicorn import UC_HOOK_CODE
    from sim.k6emu.__main__ import K6Board
    check=verify(elf,image)
    syms={}
    for row in subprocess.check_output(["llvm-nm","-S",str(elf)],text=True).splitlines():
        p=row.split()
        if len(p)==4:syms[p[-1]]=(int(p[0],16),int(p[1],16))
    if syms["K6_SHARED_RESIDENT"][1]!=976:
        raise ValueError("wrong resident owner size")
    indicator=syms["k6_shared_vfo_unread"][0]&~1
    owner=syms["K6_SHARED_RESIDENT"][0]
    # Same ABI used by the earlier owner test: packets occupy first 708;
    # box.count at +12, box.unread at +13. Never store this in Rust.
    unread_offset=708+13
    with tempfile.TemporaryDirectory() as tmp:
        expected=Path(tmp)/"elf.bin"
        subprocess.run(["llvm-objcopy","-O","binary",str(elf),str(expected)],check=True)
        if expected.read_bytes()!=image.read_bytes():
            raise ValueError("image/ELF mismatch")

    def pixel(board,x,y):
        ram,reverse=board.screen.snapshot()
        controller=4+(x if reverse else 127-x)
        return int(bool(ram[y//8][controller] & (1<<(y%8))))

    def scenario(low:bool):
        with tempfile.TemporaryDirectory() as tmp:
            flash=bytearray(b"\xff"*(2*1024*1024))
            flash[0xb000:0xb004]=b"AURA"
            flash[BASE:END]=compact({})[0]
            seed=Path(tmp)/"spi.bin"
            seed.write_bytes(flash)
            with open(os.devnull,"w") as sink,contextlib.redirect_stdout(sink):
                board=K6Board(image,spi_image=seed,adc_inputs={0:0,1:0 if low else 4095},
                              collect_mmio=False)
                reads=[]
                def hooked(uc,a,size,_):
                    reads.append(uc.mem_read(owner+unread_offset,1)[0])
                board.uc.hook_add(UC_HOOK_CODE,hooked,begin=indicator,end=indicator)
                # Every case reaches >=5 battery samples in the same
                # deterministic 18-step board run.
                for _ in range(18):
                    board.run(12_000_000,2048)
                    if board.fault or board.powered_off:
                        raise RuntimeError(f"virtual CPU fault/shutdown: {board.fault}")
                unread=board.uc.mem_read(owner+unread_offset,1)[0]
                pixels=[[pixel(board,x,y) for x in range(70,84)] for y in range(8)]
                return dict(low_battery=low,unread=unread,vfo_render_calls=len(reads),
                            positive_render_calls=sum(v>0 for v in reads),
                            marker_pixel_count=sum(sum(row) for row in pixels),
                            pixel_rows=[''.join('X' if p else '.' for p in row) for row in pixels],
                            cpu_fault=board.fault,
                            virtual_ms=round(board.cycles/96000,2),
                            spi_image_modified=board.flash_data!=flash)

    healthy=scenario(False)
    low=scenario(True)
    if healthy["unread"]!=0 or healthy["marker_pixel_count"]!=0:
        raise RuntimeError("marker not blank with healthy/no-unread case")
    if low["unread"]!=1 or low["positive_render_calls"]<1:
        raise RuntimeError("trusted resident LOW BATTERY was not observed by live VFO")
    if low["marker_pixel_count"]!=5 or low["spi_image_modified"] or healthy["spi_image_modified"]:
        raise RuntimeError("VFO badge pixels or unexpected SPI mutation")
    return dict(passed=True,linked_gate=check,
                image_sha256=hashlib.sha256(image.read_bytes()).hexdigest(),
                flash_delta_bytes=image.stat().st_size-122016,
                healthy=healthy,low_battery=low,
                controls="read only; factory standby indicator; no LED, action, persistence or Designer theme overlay",
                physical_radio_access=False)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("image",type=Path)
    p.add_argument("elf",type=Path)
    a=p.parse_args()
    print(json.dumps(exercise(a.image,a.elf),indent=2))
