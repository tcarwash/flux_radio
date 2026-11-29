#!/usr/bin/env python3
"""Virtual K6 API27 cable capability, library read, install and readback check.

Only exercises an ephemeral Unicorn K6Board: no real USB/serial ports, SPI
device, RF, PTT or user module signing keys. The optional --install-virtual
writes ONLY the board's in-memory flash image using the production cable
protocol, then reads it back, never any physical hardware.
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
import time
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tools")]
from k6_shared_api27_link_gate import verify
from k6_user_store_migrate import BASE,END,compact


class VirtualPort:
    def __init__(self, board):
        self.board=board
        self.offset=0
        self.closed=False
        self.requests=[]

    def reset_input_buffer(self):
        self.offset=len(self.board.uart_tx)

    def write(self,data):
        self.requests.append(bytes(data))
        self.board.inject_uart_rx(data)
        return len(data)

    def read(self,size):
        if self.offset==len(self.board.uart_tx):
            self.advance(65536)
        b=bytes(self.board.uart_tx[self.offset:self.offset+size])
        self.offset+=len(b)
        return b

    def close(self):
        self.closed=True

    def advance(self,instructions):
        self.board.run(instructions)
        if self.board.fault:
            raise RuntimeError(f"virtual CPU fault during cable exchange: {self.board.fault}")

    def monotonic(self):
        return self.board.cycles/96_000_000

    def sleep(self,seconds):
        self.advance(round(seconds*96_000_000/self.board.cpi))


def exercise(image:Path,elf:Path,*,install_virtual:bool=False,
             remove_virtual:bool=False,
             expected_designer:bool|None=None) -> dict:
    if remove_virtual and not install_virtual:
        raise ValueError("virtual removal requires an installed virtual test module")
    from unicorn import UC_HOOK_MEM_WRITE
    from modem import k6mod
    from sim.k6emu.__main__ import K6Board
    from tools import k6_install

    gate=verify(elf,image)
    with tempfile.TemporaryDirectory(prefix="k6-cable-elf-") as tmp:
        binary=Path(tmp)/"rebuild.bin"
        subprocess.run(["llvm-objcopy","-O","binary",str(elf),str(binary)],check=True)
        if binary.read_bytes()!=image.read_bytes():
            raise ValueError("ELF/image mismatch: refusing cable test")

    syms={}
    for line in subprocess.check_output(["llvm-nm","-S",str(elf)],text=True).splitlines():
        p=line.split()
        if len(p)==4:syms[p[-1]]=int(p[0],16)
    floor,top=syms["__euninit"],syms["_stack_start"]
    with tempfile.TemporaryDirectory(prefix="k6-cable-sim-") as td:
        spi=bytearray(b"\xff"*(2*1024*1024))
        spi[0xb000:0xb004]=b"AURA"
        spi[BASE:END]=compact({})[0]
        seed=Path(td)/"seed.spi"
        seed.write_bytes(spi)
        with open(os.devnull,"w") as quiet,contextlib.redirect_stdout(quiet):
            board=K6Board(image,spi_image=seed,collect_mmio=False,
                          adc_inputs={0:0,1:0})
            port=VirtualPort(board)
            port.advance(70_000_000)
            stack={"min_sp":top,"samples":0}
            def stack_hook(uc,access,addr,size,value,user):
                sp=uc.reg_read(board.arm.UC_ARM_REG_SP)
                if floor<=sp<=top:
                    stack["min_sp"]=min(stack["min_sp"],sp)
                    stack["samples"]+=1
            board.uc.hook_add(UC_HOOK_MEM_WRITE,stack_hook,begin=floor,end=top-1)
            original_time=k6_install.time
            k6_install.time=SimpleNamespace(monotonic=port.monotonic,
                                            sleep=port.sleep,time=time.time)
            try:
                cable=k6_install.Cable(port,log=lambda _:None)
                if not cable.handshake(k6_install.CABLE_HANDSHAKE,wait=3.0):
                    raise RuntimeError("virtual cable handshake failed")
                caps=cable.capabilities()
                if caps["module_api_max"]!=27 or not caps["cable_only"]:
                    raise RuntimeError("C/Rust loader and cable API levels disagree")
                if expected_designer is not None and caps["designer"] != expected_designer:
                    raise RuntimeError("Designer feature and K6CP capability mismatch")
                info=cable.info()
                if info["slots"]!=32 or info["protocol"] not in (4,5):
                    raise RuntimeError("unexpected virtual cable protocol")
                watermark=cable.serial_watermark()
                directory=cable.library_directory()
                if directory is None or directory:
                    raise RuntimeError("unexpected nonempty simulated KUL2 directory")
                installation=None
                removal=None
                if install_virtual:
                    code,entry=k6mod.build(str(ROOT/"c/k6/mod/hostprobe.c"))
                    signed=k6mod.image(code,entry,0x6B60001D,None,level=6,lib=29)
                    r,have,total,put=cable.send_image(signed,1)
                    if r!=3 or have!=total or put!=len(signed):
                        raise RuntimeError(f"KUL2 install rejected: {r,have,total,put}")
                    if cable.library_read(29,len(signed))!=signed:
                        raise RuntimeError("KUL2 install readback mismatched")
                    installation={"bytes":len(signed),"result":r,
                                  "chunks":total,"readback_match":True}
                    if remove_virtual:
                        removal_image=k6mod.image(
                            b"K6ERASE",0,0x6B60001E,None,level=1,lib=29,remove=True)
                        r,have,total,put=cable.send_image(removal_image,2)
                        # A logical KUL2 removal acknowledges zero installed
                        # payload bytes, not the ERASE envelope length.
                        if r!=3 or have!=total or put!=0:
                            raise RuntimeError(
                                f"KUL2 module removal rejected: {r,have,total,put}")
                        # Readback checks the directory, not just old raw
                        # flash contents (KUL2 erase is a logical deletion).
                        removed_directory=cable.library_directory()
                        if removed_directory is None or 29 in removed_directory:
                            raise RuntimeError("KUL2 virtual removal left module in directory")
                        removal={"bytes":len(removal_image),"result":r,
                                 "chunks":total,"directory_absent":True}
                if cable.call(k6_install.CMD_END)!=b"":
                    raise RuntimeError("cable END response unexpected")
            finally:
                k6_install.time=original_time
            if board.fault or board.powered_off or not stack["samples"]:
                raise RuntimeError("CPU fault/shutdown or stack not observed")
            margin=stack["min_sp"]-floor
            if margin<512:
                raise RuntimeError(f"unsafe virtual main stack margin: {margin}")
            return {"passed":True,"capability_api_max":caps["module_api_max"],
                    "designer_capability":caps["designer"],
                    "protocol":info["protocol"],"module_slots":info["slots"],
                    "serial_watermark":watermark,
                    "virtual_install":installation,"virtual_remove":removal,
                    "cable_request_bytes":sum(len(x) for x in port.requests),
                    "main_stack_margin_observed":margin,
                    "virtual_ms":round(board.cycles/96000,2),
                    "cpu_fault":board.fault,
                    "physical_radio_access":False,
                    "flash_bytes":gate["flash_bytes"],
                    "not_qualified":["physical cable","hardware SPI",
                                     "modem RF TX/RX","combined IRQ load"]}


def main()->int:
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("image",type=Path)
    ap.add_argument("elf",type=Path)
    ap.add_argument("--install-virtual",action="store_true",
                    help="write/readback a test module in in-memory virtual KUL2")
    ap.add_argument("--remove-virtual",action="store_true",
                    help="after virtual install, verify signed removal and directory deletion")
    ap.add_argument("--expect-designer",choices=("yes","no"),default=None)
    a=ap.parse_args()
    expected=None if a.expect_designer is None else a.expect_designer=="yes"
    print(json.dumps(exercise(a.image,a.elf,install_virtual=a.install_virtual,
                              remove_virtual=a.remove_virtual,
                              expected_designer=expected),indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
