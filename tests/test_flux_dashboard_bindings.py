from pathlib import Path
import subprocess
import pytest

ROOT=Path(__file__).resolve().parents[1]
SOURCES=[str(ROOT/p) for p in ("tests/c/flux_dashboard_bindings_test.c","c/common/flux_dashboard_bindings.c","c/common/flux_display.c")]

@pytest.mark.parametrize("cpu",["native","cortex-m0","cortex-m4"])
def test_dashboard_bindings(tmp_path,cpu):
    exe=tmp_path/"probe"
    common=["-Wall","-Wextra","-Werror","-I"+str(ROOT),*SOURCES]
    if cpu=="native":
        subprocess.run(["cc","-std=c11","-O2",*common,"-o",str(exe)],check=True)
        subprocess.run([str(exe)],check=True)
        return
    u=pytest.importorskip("unicorn")
    from unicorn import arm_const as A
    arch="thumbv6m-none-eabi" if cpu=="cortex-m0" else "thumbv7em-none-eabi"
    link=tmp_path/"link.ld"
    link.write_text("SECTIONS { . = 0x20001000; .text : { *(.text*) *(.rodata*) } "
                    ".data : { *(.data*) } .bss : { *(.bss*) *(COMMON) } }\n")
    subprocess.run(["clang","--target="+arch,"-mcpu="+cpu,"-mthumb","-Oz",
        "-ffreestanding","-fno-builtin","-nostdlib","-DBARE_METAL",
        "-ffunction-sections","-fdata-sections","-fuse-ld=lld",
        *common,"-Wl,--gc-sections,-e,probe,-T,"+str(link),"-o",str(exe)],check=True)
    binary=tmp_path/"probe.bin"
    subprocess.run(["llvm-objcopy","-O","binary",str(exe),str(binary)],check=True)
    syms={v[2]:int(v[0],16) for line in subprocess.check_output(["llvm-nm",str(exe)],text=True).splitlines() if len(v:=line.split())==3}
    mu=u.Uc(u.UC_ARCH_ARM,u.UC_MODE_THUMB|u.UC_MODE_MCLASS)
    mu.ctl_set_cpu_model(A.UC_CPU_ARM_CORTEX_M0 if cpu=="cortex-m0" else A.UC_CPU_ARM_CORTEX_M4)
    mu.mem_map(0x20000000,0x10000);mu.mem_write(0x20001000,binary.read_bytes())
    mu.reg_write(A.UC_ARM_REG_SP,0x2000fff0);mu.reg_write(A.UC_ARM_REG_LR,0x20000001)
    mu.emu_start(syms["probe"]|1,0x20000000,count=5000000)
    assert mu.reg_read(A.UC_ARM_REG_PC)==0x20000000
    assert mu.reg_read(A.UC_ARM_REG_R0)==0, f"failed C test line {mu.reg_read(A.UC_ARM_REG_R0)}"
