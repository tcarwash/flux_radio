"""Full RX resource/DMA/PCM/capture lifecycle on fake MMIO and Thumb.
Not actual radio hardware; deliberately no live serial/RF/flash access.
"""
from pathlib import Path
import shutil
import subprocess
import pytest

ROOT=Path(__file__).resolve().parents[1]
CC=shutil.which("clang")
C=ROOT/"c/common"
K=ROOT/"c/k6"
F=ROOT/"tests/c"
SOURCES=[
 str(C/"sample_service.c"),str(C/"sample_capture.c"),
 str(C/"sample_targets.c"),
 str(K/"gp0_rx_stage.c"),str(K/"gp0_rx_pcm.c"),
 str(K/"sample_rx_resources.c"),str(K/"sample_rx_mmio.c"),
 str(K/"sample_rx_backend.c"),str(K/"sample_rx_target_bind.c"),
 str(F/"test_sample_rx_backend.c")
]

@pytest.mark.parametrize("board,chip",[
    ("FST_K6_FD6818B","FST_CHIP_FD6818B"),
    ("FST_K6_ORANGE_FD6818","FST_CHIP_FD6818")])
@pytest.mark.skipif(CC is None,reason="clang needed")
def test_integrated_backend_native(tmp_path,board,chip):
    out=tmp_path/"rx-model"
    subprocess.run([CC,"-std=c11","-Wall","-Wextra","-Werror",
                    "-fsanitize=address,undefined",
                    "-DGRB_TEST_BOARD="+board,"-DGRB_TEST_CHIP="+chip,
                    "-I",str(C),"-I",str(K),*SOURCES,"-o",str(out)],check=True)
    subprocess.run([str(out)],check=True)

@pytest.mark.parametrize("board,chip",[
    ("FST_K6_FD6818B","FST_CHIP_FD6818B"),
    ("FST_K6_ORANGE_FD6818","FST_CHIP_FD6818")])
@pytest.mark.skipif(CC is None or not shutil.which("ld.lld"),reason="ARM toolchain needed")
def test_integrated_backend_thumb(tmp_path,board,chip):
    from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS
    from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_R0,UC_ARM_REG_PC
    from elftools.elf.elffile import ELFFile
    elf=tmp_path/"rx-model.elf"
    subprocess.run([CC,"--target=arm-none-eabi","-mcpu=cortex-m0",
                    "-mthumb","-Oz","-ffreestanding","-fno-builtin",
                    "-nostdlib","-fuse-ld=lld","-DRXM_TARGET_TEST",
                    "-DGRB_TEST_BOARD="+board,"-DGRB_TEST_CHIP="+chip,
                    "-DGRB_TARGET_TEST","-I",str(C),"-I",str(K),
                    *SOURCES,str(F/"sample_capture_target_runtime.c"),
                    "-Wl,-Ttext=0x10000,-e,main","-o",str(elf)],check=True)
    emu=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
    emu.mem_map(0x10000,0x60000)
    emu.mem_map(0x20000000,0x10000)
    with elf.open("rb") as f:
        e=ELFFile(f);entry=e.header.e_entry
        for segment in e.iter_segments():
            if segment.header.p_type=="PT_LOAD" and segment.header.p_filesz:
                emu.mem_write(segment.header.p_vaddr,segment.data())
    sentinel=0x6ff00
    emu.reg_write(UC_ARM_REG_SP,0x2000fff0)
    emu.reg_write(UC_ARM_REG_LR,sentinel|1)
    emu.emu_start(entry|1,sentinel,count=40_000_000)
    assert emu.reg_read(UC_ARM_REG_PC)==sentinel
    assert emu.reg_read(UC_ARM_REG_R0)==0
