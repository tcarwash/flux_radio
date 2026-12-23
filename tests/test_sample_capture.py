"""Lifecycle regression: native sanitizer and actual Thumb machine code."""
from pathlib import Path
import shutil
import subprocess
import pytest

ROOT=Path(__file__).resolve().parents[1]
CC=shutil.which("clang")
SRC=ROOT/"c/common"
FIX=ROOT/"tests/c"
SOURCES=[str(SRC/"sample_service.c"),str(SRC/"sample_capture.c"),str(FIX/"test_sample_capture.c")]

@pytest.mark.skipif(not CC,reason="clang required")
def test_capture_native(tmp_path):
    exe=tmp_path/"capture"
    subprocess.run([CC,"-std=c11","-Wall","-Wextra","-Werror","-fsanitize=address,undefined",
                    "-I",str(SRC),*SOURCES,"-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)

@pytest.mark.skipif(not CC or not shutil.which("ld.lld"),reason="ARM clang/lld required")
def test_capture_thumb(tmp_path):
    uc=pytest.importorskip("unicorn")
    from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_R0
    ELFFile=pytest.importorskip("elftools.elf.elffile").ELFFile
    elf=tmp_path/"capture.elf"
    subprocess.run([CC,"--target=arm-none-eabi","-mcpu=cortex-m0","-mthumb","-Oz",
                    "-ffreestanding","-fno-builtin","-nostdlib","-fuse-ld=lld",
                    "-DFSC_TARGET_TEST","-I",str(SRC),*SOURCES,
                    str(FIX/"sample_capture_target_runtime.c"),
                    "-Wl,-Ttext=0x10000,-e,main","-o",str(elf)],check=True)
    emu=uc.Uc(uc.UC_ARCH_ARM,uc.UC_MODE_THUMB|uc.UC_MODE_MCLASS)
    emu.mem_map(0x10000,0x40000)
    emu.mem_map(0x20000000,0x10000)
    with elf.open("rb") as f:
        e=ELFFile(f)
        entry=e.header.e_entry
        for seg in e.iter_segments():
            if seg.header.p_type=="PT_LOAD" and seg.header.p_filesz:
                emu.mem_write(seg.header.p_vaddr,seg.data())
    sentinel=0x4ff00
    emu.reg_write(UC_ARM_REG_SP,0x2000fff0)
    emu.reg_write(UC_ARM_REG_LR,sentinel|1)
    emu.emu_start(entry|1,sentinel,count=20_000_000)
    from unicorn.arm_const import UC_ARM_REG_PC
    assert emu.reg_read(UC_ARM_REG_PC)==sentinel
    assert emu.reg_read(UC_ARM_REG_R0)==0
