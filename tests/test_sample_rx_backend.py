"""Native and isolated ARM verification of the DMA half and resource contracts."""
from pathlib import Path
import shutil
import subprocess
import pytest

ROOT=Path(__file__).resolve().parents[1]
CC=shutil.which("clang")
SRC=ROOT/"c/k6"
FIX=ROOT/"tests/c"

@pytest.mark.parametrize("name",["gp0_rx_stage","sample_rx_resources","gp0_rx_pcm"])
def test_backend_native(tmp_path,name):
    if not CC:pytest.skip("clang required")
    exe=tmp_path/name
    subprocess.run([CC,"-std=c11","-Wall","-Wextra","-Werror","-fsanitize=address,undefined",
                    "-I",str(SRC),str(SRC/(name+".c")),str(FIX/("test_"+name+".c")),
                    "-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)

@pytest.mark.parametrize("name",["gp0_rx_stage","sample_rx_resources","gp0_rx_pcm"])
def test_backend_thumb(tmp_path,name):
    if not CC or not shutil.which("ld.lld"):pytest.skip("ARM clang/lld required")
    uc=pytest.importorskip("unicorn")
    from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_R0,UC_ARM_REG_PC
    ELFFile=pytest.importorskip("elftools.elf.elffile").ELFFile
    elf=tmp_path/"backend.elf"
    subprocess.run([CC,"--target=arm-none-eabi","-mcpu=cortex-m0","-mthumb","-Oz",
                    "-ffreestanding","-fno-builtin","-nostdlib","-fuse-ld=lld",
                    "-DGRX_TARGET_TEST","-DGRP_TARGET_TEST","-I",str(SRC),str(SRC/(name+".c")),
                    str(FIX/("test_"+name+".c")),str(FIX/"sample_capture_target_runtime.c"),
                    "-Wl,-Ttext=0x10000,-e,main","-o",str(elf)],check=True)
    emu=uc.Uc(uc.UC_ARCH_ARM,uc.UC_MODE_THUMB|uc.UC_MODE_MCLASS)
    emu.mem_map(0x10000,0x40000)
    emu.mem_map(0x20000000,0x10000)
    with elf.open("rb") as f:
        e=ELFFile(f);entry=e.header.e_entry
        for seg in e.iter_segments():
            if seg.header.p_type=="PT_LOAD" and seg.header.p_filesz:
                emu.mem_write(seg.header.p_vaddr,seg.data())
    sentinel=0x4ff00
    emu.reg_write(UC_ARM_REG_SP,0x2000fff0)
    emu.reg_write(UC_ARM_REG_LR,sentinel|1)
    emu.emu_start(entry|1,sentinel,count=20_000_000)
    assert emu.reg_read(UC_ARM_REG_PC)==sentinel
    assert emu.reg_read(UC_ARM_REG_R0)==0

def test_gp0_stage_with_cycle_clocked_dma(tmp_path):
    """Actual C reducer driven by the existing GPIO/DMA peripheral model."""
    if not CC:pytest.skip("clang required")
    import ctypes as C
    from sim.k6emu.rx_dma import GpioRxDma,DMA_BASE,GPIOB_IDR,MEASURED_FREE_RUNNING_HZ
    so=tmp_path/"stage.so"
    subprocess.run([CC,"-std=c11","-O2","-shared","-fPIC","-I",str(SRC),
                    str(SRC/"gp0_rx_stage.c"),"-o",str(so)],check=True)
    lib=C.CDLL(str(so))
    class Stage(C.Structure):
        _fields_=[("half_index",C.c_uint32),("fault_count",C.c_uint32),
                  ("fault",C.c_int),("expect_tc",C.c_uint8)]
    class Half(C.Structure):
        _fields_=[("first_density",C.c_uint32),("density",C.c_int8*8)]
    Read=C.CFUNCTYPE(C.c_uint32,C.c_void_p)
    Ack=C.CFUNCTYPE(None,C.c_void_p,C.c_uint32)
    class Ops(C.Structure):
        _fields_=[("flags",Read),("remaining",Read),("ack",Ack)]
    lib.grx_reduce.argtypes=[C.POINTER(Stage),C.POINTER(Ops),C.c_void_p,
                            C.POINTER(C.c_uint32),C.POINTER(Half)]
    lib.grx_reduce.restype=C.c_int
    raw=(C.c_uint32*256)()
    raw_bytes=(C.c_uint8*1024).from_buffer(raw)
    base=0x20001000
    # Vary density and within-word bit patterns, not only all-zero/all-one.
    bits=[int((i*17+i//64)%67 < (i//64)%65) for i in range(24*512)]
    dma=GpioRxDma.measured_free_running(lambda a,v:raw_bytes.__setitem__(a-base,v),bits)
    dma.write(DMA_BASE+0x10,GPIOB_IDR)
    dma.write(DMA_BASE+0x14,base)
    dma.write(DMA_BASE+0x0c,1024)
    dma.write(DMA_BASE+0x08,1|(1<<7)|(1<<5))
    ops=Ops(Read(lambda _:dma.read(DMA_BASE)),
            Read(lambda _:dma.read(DMA_BASE+0x0c)),
            Ack(lambda _,flag:dma.write(DMA_BASE+4,flag)))
    state=Stage();out=Half()
    def advance_to(n):
        target=(n*96_000_000+MEASURED_FREE_RUNNING_HZ-1)//MEASURED_FREE_RUNNING_HZ
        dma.advance(target-dma.elapsed_cycles)
        assert dma.transfers==n
    for h in range(20):
        advance_to((h+1)*512)
        assert lib.grx_reduce(C.byref(state),C.byref(ops),None,raw,C.byref(out))==0
        assert out.first_density==h*8
        expected=[2*sum(bits[h*512+i*64:h*512+(i+1)*64])-64 for i in range(8)]
        assert list(out.density)==expected
    # Skip two halves: the sticky HT and TC flags must force a fault.
    advance_to(22*512)
    assert lib.grx_reduce(C.byref(state),C.byref(ops),None,raw,C.byref(out))==-2
    assert state.fault_count==1 and state.half_index==20
