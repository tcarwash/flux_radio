"""Hardware-facing adapter regression with fake MMIO, never a real device."""
from pathlib import Path
import shutil
import subprocess
import pytest

ROOT=Path(__file__).resolve().parents[1]
CC=shutil.which("clang")
SRC=ROOT/"c/k6"
FIX=ROOT/"tests/c"
SOURCES=[
 str(SRC/"sample_rx_resources.c"),str(SRC/"sample_rx_mmio.c"),
 str(FIX/"test_sample_rx_mmio.c")
]

@pytest.mark.skipif(not CC, reason="clang needed")
def test_mmio_transaction_native(tmp_path):
    binary=tmp_path/"sample-rx-mmio"
    subprocess.run([CC,"-std=c11","-Wall","-Wextra","-Werror",
                    "-fsanitize=address,undefined","-I",str(SRC),
                    *SOURCES,"-o",str(binary)],check=True)
    subprocess.run([str(binary)],check=True)

@pytest.mark.skipif(not CC or not shutil.which("ld.lld"),reason="ARM clang/lld needed")
def test_mmio_transaction_thumb(tmp_path):
    from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS
    from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_R0,UC_ARM_REG_PC
    from elftools.elf.elffile import ELFFile
    elf=tmp_path/"sample-rx-mmio.elf"
    subprocess.run([CC,"--target=arm-none-eabi","-mcpu=cortex-m0","-mthumb",
                    "-Oz","-ffreestanding","-fno-builtin","-nostdlib",
                    "-fuse-ld=lld","-DRXM_TARGET_TEST","-I",str(SRC),
                    *SOURCES,str(FIX/"sample_capture_target_runtime.c"),
                    "-Wl,-Ttext=0x10000,-e,main","-o",str(elf)],check=True)
    emulator=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
    emulator.mem_map(0x10000,0x60000)
    emulator.mem_map(0x20000000,0x10000)
    with elf.open("rb") as f:
        e=ELFFile(f)
        entry=e.header.e_entry
        for segment in e.iter_segments():
            if segment.header.p_type=="PT_LOAD" and segment.header.p_filesz:
                emulator.mem_write(segment.header.p_vaddr,segment.data())
    sentinel=0x6ff00
    emulator.reg_write(UC_ARM_REG_SP,0x2000fff0)
    emulator.reg_write(UC_ARM_REG_LR,sentinel|1)
    emulator.emu_start(entry|1,sentinel,count=20_000_000)
    assert emulator.reg_read(UC_ARM_REG_PC)==sentinel
    assert emulator.reg_read(UC_ARM_REG_R0)==0
