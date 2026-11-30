#!/usr/bin/env python3
"""Exact-image LCD badge under a real Designer theme, virtual K6 only.

A stock VFO-only badge never appears while a valid Designer theme owns the
frame. Compare healthy and low-battery notices, ensure themed renderer executes,
and verify badge pixels without touching physical hardware or external SPI.
"""
from __future__ import annotations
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
from k6_theme_package import pack
from k6_user_store_migrate import BASE,END,compact
from k6_install import crc16_xmodem

def symbols(elf):
    out={}
    for line in subprocess.check_output(["llvm-nm","-S","-C",str(elf)],text=True).splitlines():
        p=line.split(maxsplit=3)
        if len(p)==4:
            out[p[-1]]=(int(p[0],16),int(p[1],16))
    return out

def pixel(board,x,y):
    ram,reverse=board.screen.snapshot()
    return int(bool(ram[y//8][4+(x if reverse else 127-x)]&(1<<(y%8))))

def test(image:Path,elf:Path,expected_badge:bool=True):
    from unicorn import UC_HOOK_CODE
    from sim.k6emu.__main__ import K6Board
    with tempfile.TemporaryDirectory(prefix="flux-theme-badge-") as temp:
        expected=Path(temp)/"elf.bin"
        subprocess.run(["llvm-objcopy","-O","binary",str(elf),str(expected)],check=True)
        if expected.read_bytes()!=image.read_bytes():
            raise RuntimeError("ELF and binary not the same exact image")
    syms=symbols(elf)
    resident=syms["K6_SHARED_RESIDENT"][0]
    unread_offset=708+13
    badge_fn=syms["k6_shared_vfo_unread"][0]&~1
    candidates=[(v[0]&~1,v[1]) for k,v in syms.items()
                if k.startswith("aura::ui::designer::draw::<")]
    if not candidates or max(size for _,size in candidates)<400:
        raise RuntimeError(f"Unexpected Designer draw functions {candidates}")
    theme_fn=max(candidates,key=lambda pair:pair[1])[0]
    theme=pack("custom-11-0000000000000000",name="Badge Theme")
    def scenario(low):
        spi=bytearray(b"\xff"*(2*1024*1024))
        spi[0xb000:0xb004]=b"AURA"
        spi[BASE:END]=compact({31:theme})[0]
        payload=bytearray(212)
        payload[161]=(33<<2)|2  # Theme 33 selects Designer library slot 31.
        spi[0x9010:0x9010+212]=payload
        spi[0x9010+212:0x9010+214]=crc16_xmodem(payload).to_bytes(2,"little")
        with tempfile.TemporaryDirectory(prefix="flux-theme-badge-spi-") as temp:
            seed=Path(temp)/"spi.bin";seed.write_bytes(spi)
            with open(os.devnull,"w") as quiet,contextlib.redirect_stdout(quiet):
                board=K6Board(image,spi_image=seed,adc_inputs={0:0,1:0 if low else 4095},collect_mmio=False)
                count={"designer":0,"badge_calls":0,"badge_with_unread":0}
                def on_theme(uc,addr,size,_):
                    count["designer"]+=1
                def on_badge(uc,addr,size,_):
                    count["badge_calls"]+=1
                    if uc.mem_read(resident+unread_offset,1)[0]:
                        count["badge_with_unread"]+=1
                board.uc.hook_add(UC_HOOK_CODE,on_theme,begin=theme_fn,end=theme_fn)
                board.uc.hook_add(UC_HOOK_CODE,on_badge,begin=badge_fn,end=badge_fn)
                for _ in range(18):
                    board.run(12_000_000,2048)
                    if board.fault or board.powered_off:
                        raise RuntimeError(f"CPU fault: {board.fault}")
                sample=[[pixel(board,x,y) for x in range(73,80)] for y in range(8)]
                before={
                    "low":low,"unread":board.uc.mem_read(resident+unread_offset,1)[0],
                    "render_calls":dict(count),"badge_pixels":sum(map(sum,sample)),
                    "pixels":["".join("X" if x else "." for x in row) for row in sample],
                    "spi_unchanged":board.flash_data==spi,"fault":board.fault,
                    "virtual_ms":round(board.cycles/96000,2),
                }
                if low and expected_badge:
                    # Real physical-key path, still only on virtual K6Board:
                    # launcher, two rows down to Inbox, local MENU ACK, exit.
                    def tap(key):
                        board.press_key(key,True)
                        board.run(3_000_000,2048)
                        board.press_key(key,False)
                        board.run(8_000_000,2048)
                    for key in ("MENU","DOWN","DOWN","MENU","MENU","EXIT","EXIT"):
                        tap(key)
                        if board.fault or board.powered_off:
                            raise RuntimeError(f"Virtual local key {key}: CPU fault {board.fault}")
                    board.run(7_000_000,2048)
                    after=[[pixel(board,x,y) for x in range(73,80)] for y in range(8)]
                    before["after_local_ack"]={
                        "unread":board.uc.mem_read(resident+unread_offset,1)[0],
                        "pixels":["".join("X" if x else "." for x in row) for row in after],
                        "badge_pixels":sum(map(sum,after)),
                        "spi_unchanged":board.flash_data==spi,
                    }
                return before
    healthy=scenario(False)
    low=scenario(True)
    if healthy["unread"]!=0 or low["unread"]!=1:
        raise RuntimeError("Resident notification state not reached")
    if healthy["render_calls"]["designer"]==0 or low["render_calls"]["designer"]==0:
        raise RuntimeError("Themed VFO renderer was not entered")
    if not healthy["spi_unchanged"] or not low["spi_unchanged"]:
        raise RuntimeError("Unexpected virtual SPI mutation")
    if expected_badge:
        expected_pixels=[".......","...X...","...X...","...X...","...X...",".......","...X...","......."]
        if low["pixels"]!=expected_pixels:
            raise RuntimeError(f"Unread badge not exact or obscured: {low['pixels']!r}")
        if healthy["badge_pixels"]!=0:
            raise RuntimeError(f"Healthy case unexpectedly shows badge: {healthy['pixels']!r}")
        ack=low.get("after_local_ack",{})
        if ack.get("unread")!=0 or ack.get("badge_pixels")!=0 or not ack.get("spi_unchanged"):
            raise RuntimeError(f"Local themed Inbox ACK did not clear badge safely: {ack!r}")
    return {
        "passed":True, "theme":"valid K6T selection=33 slot=31",
        "image_sha256":hashlib.sha256(image.read_bytes()).hexdigest(),
        "healthy":healthy,"unread":low,"expected_badge":expected_badge,
        "no_physical_hardware":True,
    }

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("image",type=Path);p.add_argument("elf",type=Path)
    p.add_argument("--observe-only",action="store_true",
                   help="log existing behavior without expecting badge pixels")
    a=p.parse_args()
    print(json.dumps(test(a.image,a.elf,expected_badge=not a.observe_only),indent=2))
