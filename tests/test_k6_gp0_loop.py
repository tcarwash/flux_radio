"""Host mock and position-independent module build, not a hardware test."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "c/k6/mod/gp0loop.c"

@pytest.mark.skipif(not shutil.which("cc"), reason="host compiler required")
def test_gp0loop_guard_and_cleanup(tmp_path):
    harness = tmp_path / "mock.c"
    harness.write_text(r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
#include "c/k6/k6_mod.h"
extern int k6_main(const k6_api_t *);
static unsigned mode, pull, ahb, ccr, apb, fail, writes, steps, last;
static uint16_t r33, state, pa, chip;
static const uint16_t initial = 0xd200;
uint32_t rd(uint32_t a) {
    switch (a) {
    case 0x48000400: return mode;
    case 0x4800040c: return pull;
    case 0x48000410: return fail==3 ? 0 : ((pull & 12)==4 ? 2 : 0);
    case 0x40021014: return ahb;
    case 0x40021018: return apb;
    case 0x40020008: return ccr;
    default: assert(0); return 0;
    }
}
void wr(uint32_t a,uint32_t v) {
    assert(a==0x4800040c); /* No GPIO output mode, clock or DMA writes. */
    assert((v & ~12u)==(pull & ~12u));
    if (v != 0x84) assert(r33 & 0x100);
    pull=v;
}
int power_off(void) { return fail==7 && steps>=2; }
static int key(void) { return fail==4 && steps>=2; }
static void delay(uint32_t us) { assert(us==2000); steps++; }
static void say(const char *v) {
    if (!strncmp(v,"gp0loop correlated=",19)) last = v[22]=='1';
}
static uint16_t rfread(uint8_t a) {
    switch(a) {
    case 0: return chip;
    case 0x30: return state;
    case 0x36: return pa;
    case 0x33: return r33;
    case 0x0a: return (fail==5 ? 0 : ((pull&12)==4 ? 1:0)) | 0x4000;
    default: assert(0); return 0;
    }
}
static int rfwrite(uint8_t a, uint16_t v) {
    assert(a==0x33);
    assert((v & ~0x100)==(initial & ~0x100));
    writes++;
    if (v==initial) { assert(pull==0x84); if(fail==8) return -1; }
    if (fail==1 && v!=initial) return -1;
    if (fail==2 && v!=initial) return 0;
    r33=v; return 0;
}
static void reset(unsigned f) {
    mode=ahb=ccr=apb=writes=steps=last=0; fail=f;
    pull=0x84; r33=initial; state=0xbff1; pa=0x22; chip=0x4829;
}
static void unchanged(void) { assert(pull==0x84 && r33==initial); }
int main(void) {
    k6_api_t api={0}; api.level=2; api.fd_read=rfread; api.fd_write=rfwrite;
    api.key_down=key; api.delay_us=delay; api.say=say;
    reset(0); assert(k6_main(&api)==1 && writes==2 && steps==16); unchanged();
    reset(1); assert(k6_main(&api)==-5 && steps==0); unchanged();
    reset(2); assert(k6_main(&api)==-5 && steps==0); unchanged();
    reset(3); assert(k6_main(&api)==-6); unchanged();
    reset(4); assert(k6_main(&api)==-2); unchanged();
    reset(5); assert(k6_main(&api)==0); unchanged();
    reset(7); assert(k6_main(&api)==-2); unchanged();
    reset(8); assert(k6_main(&api)==-7 && pull==0x84);
    reset(0); mode=4; assert(k6_main(&api)==-4 && !writes); unchanged();
    reset(0); ahb=ccr=1; assert(k6_main(&api)==-4 && !writes); unchanged();
    reset(0); apb=1u<<18; assert(k6_main(&api)==-4 && !writes); unchanged();
    reset(0); state=0xc1fe; assert(k6_main(&api)==-4 && !writes); unchanged();
    reset(0); pa=0xa2; assert(k6_main(&api)==-4 && !writes); unchanged();
    reset(0); chip=0x4819; assert(k6_main(&api)==-3 && !writes); unchanged();
    return 0;
}
''')
    exe = tmp_path / "mock"
    subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                    "-DGP0_TEST", "-I", str(ROOT), str(harness), str(SRC),
                    "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)

@pytest.mark.skipif(not all(shutil.which(x) for x in
                            ("clang", "ld.lld", "llvm-objcopy", "llvm-nm")),
                    reason="ARM module toolchain required")
@pytest.mark.parametrize("name", ["gp0input", "gp0loop"])
def test_gp0_module_build(name):
    from modem import k6mod
    code, entry = k6mod.build(str(SRC.with_name(name + ".c")))
    assert 0 <= entry < len(code) < 2048
