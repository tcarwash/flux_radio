"""Radio identity and receive-sample capability gate, host + Cortex-M0."""
from pathlib import Path
import shutil
import subprocess
import pytest
ROOT=Path(__file__).resolve().parents[1]
C=ROOT/"c/common"
FIX=ROOT/"tests/c"
CC=shutil.which("clang")
SOURCES=[str(C/"sample_targets.c"),str(FIX/"test_sample_targets.c")]

@pytest.mark.skipif(not CC,reason="clang required")
def test_target_policy_native(tmp_path):
    exe=tmp_path/"target"
    subprocess.run([CC,"-std=c11","-Wall","-Wextra","-Werror",
                    "-fsanitize=address,undefined","-I",str(C),*SOURCES,
                    "-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)

@pytest.mark.skipif(not CC or not shutil.which("ld.lld"),reason="ARM clang/lld needed")
def test_target_policy_thumb(tmp_path):
    from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS
    from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_R0,UC_ARM_REG_PC
    from elftools.elf.elffile import ELFFile
    exe=tmp_path/"target.elf"
    # C fixture only printf is excluded at target compile.
    subprocess.run([CC,"--target=arm-none-eabi","-mcpu=cortex-m0","-mthumb",
                    "-Oz","-ffreestanding","-fno-builtin","-nostdlib",
                    "-fuse-ld=lld","-DFST_TARGET_TEST","-I",str(C),
                    *SOURCES,str(FIX/"sample_capture_target_runtime.c"),
                    "-Wl,-Ttext=0x10000,-e,main","-o",str(exe)],check=True)
    emu=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
    emu.mem_map(0x10000,0x60000);emu.mem_map(0x20000000,0x10000)
    with exe.open("rb") as f:
        elf=ELFFile(f);entry=elf.header.e_entry
        for seg in elf.iter_segments():
            if seg.header.p_type=="PT_LOAD" and seg.header.p_filesz:
                emu.mem_write(seg.header.p_vaddr,seg.data())
    sentinel=0x6ff00
    emu.reg_write(UC_ARM_REG_SP,0x2000fff0)
    emu.reg_write(UC_ARM_REG_LR,sentinel|1)
    emu.emu_start(entry|1,sentinel,count=10_000_000)
    assert emu.reg_read(UC_ARM_REG_PC)==sentinel
    assert emu.reg_read(UC_ARM_REG_R0)==0
