"""GP0 weak-pull speed probe: host safety and Cortex-M0 binary checks.

Mocked RFIC confirms register restoration and prohibition of TX,
output-mode changes, timer writes and DMA writes; not hardware evidence.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "c/k6/mod/gp0step.c"


@pytest.mark.skipif(not shutil.which("cc"), reason="host C compiler needed")
def test_gp0step_safety_and_cleanup(tmp_path):
    harness = tmp_path / "gp0step-mock.c"
    harness.write_text(r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
#include "c/k6/k6_mod.h"
extern int k6_main(const k6_api_t *);
static unsigned mode,pull,ahb,ccr,apb,fail,writes,steps,reports,elapsed_us;
static uint16_t r33,r34,r51,state,pa,chip;
static const uint16_t initial=0x9000;
uint32_t rd(uint32_t a) {
    switch(a) {
    case 0x48000400: return mode;
    case 0x4800040c: return pull;
    case 0x48000410: return fail==3 && steps>=1 ? 0 : ((pull&12)==4 ? 2:0);
    case 0x40021014: return ahb;
    case 0x40021018: return apb;
    case 0x40020008: return ccr;
    default: assert(0);return 0;
    }
}
void wr(uint32_t a,uint32_t v) {
    assert(a==0x4800040c); /* MCU output/direction/clock/DMA never touched. */
    assert((v&~12u)==(pull&~12u));
    assert((r33&0x100)!=0); /* chip's strong GP0 driver disabled */
    pull=v;
}
int power_off(void) {return fail==7 && steps>=3;}
static int key(void) {return fail==4 && steps>=2;}
static void delay(uint32_t us) {
    assert(us==2000 || us==1000 || us==500 || us==250 ||
           us==125 || us==64 || us==32);
    steps++;
    elapsed_us+=us;
}
static uint32_t ms(void) {return elapsed_us/1000u;}
static void say(const char *s) {
    assert(strlen(s)<60);
    assert(strncmp(s,"gp0step ",8)==0);
    reports++;
}
static uint16_t rfread(uint8_t r) {
    switch(r) {
    case 0: return chip;
    case 0x30: return state;
    case 0x36: return pa;
    case 0x33: return r33;
    case 0x34: return r34;
    case 0x51: return (fail==11 && steps>=2) ? (r51^1):r51;
    case 0x0a:
        if(fail==5) return 0; /* input not routed */
        return (pull&12)==4 ? 1:0;
    default: assert(0);return 0;
    }
}
static int rfwrite(uint8_t r,uint16_t v) {
    assert(r==0x33);
    assert((v&~0x100u)==(initial&~0x100u));
    writes++;
    if(v==initial) {assert(pull==0x84);if(fail==8)return -1;}
    if(v!=initial && fail==1) return -1;
    if(v!=initial && fail==2) return 0;
    r33=v; return 0;
}
static void reset(unsigned test) {
    mode=ahb=ccr=apb=writes=steps=reports=elapsed_us=0;fail=test;
    pull=0x84;r33=initial;r34=0;r51=0x9037;
    state=0xbff1;pa=0x22;chip=0x4829;
}
static void unchanged(void) {assert(r33==initial && pull==0x84);}
int main(void) {
    k6_api_t api={0};
    api.level=2;api.fd_read=rfread;api.fd_write=rfwrite;
    api.key_down=key;api.delay_us=delay;api.ms=ms;api.say=say;
    reset(0);assert(k6_main(&api)==1 && steps==168 &&
                    reports==15 && writes==2);unchanged();
    reset(1);assert(k6_main(&api)==-5);unchanged();
    reset(2);assert(k6_main(&api)==-5);unchanged();
    reset(3);assert(k6_main(&api)==-6);unchanged();
    reset(4);assert(k6_main(&api)==-2);unchanged();
    reset(5);assert(k6_main(&api)==0);unchanged();
    reset(7);assert(k6_main(&api)==-2);unchanged();
    reset(8);assert(k6_main(&api)==-7 && pull==0x84);
    reset(0);mode=4;assert(k6_main(&api)==-4 && !writes);unchanged();
    reset(0);ahb=ccr=1;assert(k6_main(&api)==-4 && !writes);unchanged();
    reset(0);apb=1u<<18;assert(k6_main(&api)==-4 && !writes);unchanged();
    reset(0);state=0xc1fe;assert(k6_main(&api)==-4 && !writes);unchanged();
    reset(0);pa=0xa2;assert(k6_main(&api)==-4 && !writes);unchanged();
    reset(0);chip=0x4819;assert(k6_main(&api)==-3 && !writes);unchanged();
    reset(0);assert(api.level==2);api.level=1;
    assert(k6_main(&api)==-3 && !writes);unchanged();
    api.level=2;reset(11);assert(k6_main(&api)==-7);unchanged();
    return 0;
}
''')
    binary = tmp_path / "gp0step-mock"
    subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                    "-DGP0_TEST", "-I", str(ROOT), str(harness), str(SRC),
                    "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)


@pytest.mark.skipif(not all(shutil.which(x) for x in
                            ("clang", "ld.lld", "llvm-objcopy", "llvm-nm")),
                    reason="ARM module toolchain required")
def test_gp0step_arm_image():
    from modem import k6mod
    code, entry = k6mod.build(str(SRC))
    assert 0 <= entry < len(code) < 4096
    assert len(code) < 2048
