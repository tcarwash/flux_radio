#!/usr/bin/env python3
"""Instruction counts for isolated Thumb GP0 reduction and discriminator."""
import json
from pathlib import Path
import subprocess
import tempfile
from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS,UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC,UC_ARM_REG_R0
from elftools.elf.elffile import ELFFile
ROOT=Path(__file__).resolve().parents[1]
def run():
    with tempfile.TemporaryDirectory() as d:
        elf=Path(d)/"profile.elf"
        subprocess.run(["clang","--target=arm-none-eabi","-mcpu=cortex-m0","-mthumb","-Oz",
            "-ffreestanding","-fno-builtin","-nostdlib","-fuse-ld=lld",
            "-I",str(ROOT/"c/k6"),str(ROOT/"c/k6/gp0_rx_stage.c"),
            str(ROOT/"c/k6/gp0_rx_pcm.c"),str(ROOT/"tests/c/gp0_rx_pcm_profile.c"),
            "-Wl,-Ttext=0x10000,-e,setup","-o",str(elf)],check=True)
        emu=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
        emu.mem_map(0x10000,0x60000);emu.mem_map(0x20000000,0x10000)
        with elf.open("rb") as f:
            e=ELFFile(f)
            for seg in e.iter_segments():
                if seg.header.p_type=="PT_LOAD" and seg.header.p_filesz:
                    emu.mem_write(seg.header.p_vaddr,seg.data())
            syms={s.name:s.entry.st_value for s in e.get_section_by_name(".symtab").iter_symbols()}
        sentinel=0x6ff00
        def call(name):
            emu.reg_write(UC_ARM_REG_SP,0x2000fff0);emu.reg_write(UC_ARM_REG_LR,sentinel|1)
            emu.emu_start(syms[name]|1,sentinel,count=100000)
            assert emu.reg_read(UC_ARM_REG_PC)==sentinel and emu.reg_read(UC_ARM_REG_R0)==0,name
        call("setup")
        count=[0]
        def hook(*_):count[0]+=1
        token=emu.hook_add(UC_HOOK_CODE,hook)
        counts=[]
        for _ in range(512):
            call("prepare");count[0]=0;call("irq_step");counts.append(count[0]);call("drain")
        emu.hook_del(token)
    return dict(halves=len(counts),min_instructions=min(counts),
                mean_instructions=round(sum(counts)/len(counts),1),
                max_instructions=max(counts),scope="isolated Thumb instruction count; not hardware cycles")
if __name__=="__main__":print(json.dumps(run(),indent=2))
