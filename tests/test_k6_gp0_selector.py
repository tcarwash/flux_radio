"""Isolated REG_51[14] storage probe tests; this cannot prove CDCSS modulation."""
import shutil
import subprocess
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/"c/k6/mod/gp0sel.c"

@pytest.mark.skipif(not shutil.which("cc"), reason="C host compiler required")
def test_selector_guarded_cleanup(tmp_path):
    harness=tmp_path/"selector-mock.c"
    harness.write_text(r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
#include "c/k6/k6_mod.h"
extern int k6_main(const k6_api_t *);
static uint32_t moder,pupdr,ahb,apb,dma;
static uint16_t r33,r34,r51,r30,r36,chip;
static unsigned fault,cnt,writes51,writes33,pullwrites,delay_count,reports;
static const uint16_t init51=0x9037u;
uint32_t rd(uint32_t a){
    switch(a){
    case 0x48000400u: return (fault==10 && cnt>=2) ? moder|4u : moder;
    case 0x4800040cu: return pupdr;
    case 0x48000410u: return (fault==5 ? 0 :
                            (pupdr & 12u)==4u ? 2u : 0u);
    case 0x40021014u: return ahb;
    case 0x40021018u: return apb;
    case 0x40020008u: return dma;
    default: assert(0);return 0;
    }
}
void wr(uint32_t a,uint32_t v){
    assert(a==0x4800040cu);
    assert((v&~12u)==(pupdr&~12u)); /* no GPIO output/clock writes */
    assert(r33&0x100u); /* RFIC output must be disabled */
    pupdr=v;pullwrites++;
}
int power_off(void){return fault==7 && cnt>=2;}
static int key(void){return fault==6 && cnt>=2;}
static void delay(uint32_t us){assert(us==2000);delay_count++;cnt++;}
static uint16_t rfread(uint8_t r){
    switch(r){
    case 0x00:return chip;
    case 0x30:return r30;
    case 0x36:return (fault==9 && cnt>=2) ? (uint16_t)(r36|0x80u) : r36;
    case 0x33:return r33;
    case 0x34:return r34;
    case 0x51:return r51;
    case 0x0a:return (pupdr&12u)==4u ? 1u : 0u;
    case 0x60:return 0;
    default: assert(0);return 0;
    }
}
static int rfwrite(uint8_t r,uint16_t v){
    assert(r==0x33 || r==0x51);
    if(r==0x33){
        assert((v&~0x100u)==(0x9000u&~0x100u));
        if(v==0x9100 && fault==1)return -1;
        if(v==0x9100 && fault==2)return 0;
        /* Simulate a register partly changed despite an error return. */
        if(v==0x9100 && fault==15){r33=v;writes33++;return -1;}
        r33=v;writes33++;
    }else{
        assert(v==init51 || v==(init51|0x4000u));
        writes51++;
        if(v==(init51|0x4000u) && fault==3)return -1;
        if(v==(init51|0x4000u) && fault==4)return 0;
        /* Error return after changing the bit still requires cleanup. */
        if(v==(init51|0x4000u) && fault==14){r51=v;return -1;}
        if(v==init51 && fault==8)return -1;
        r51=v;
    }
    return 0;
}
static void say(const char *s){
    assert(strlen(s)<60 && !strncmp(s,"gp0sel ",7));
    reports++;
}
static void reset(unsigned f){
    moder=ahb=apb=dma=0;pupdr=0x84;
    r33=0x9000;r34=0;r51=init51;r30=0xbff1;r36=0x22;chip=0x4829;
    fault=f;cnt=writes51=writes33=pullwrites=delay_count=reports=0;
}
static void unchanged(void){
    assert(r33==0x9000 && r51==init51 && pupdr==0x84);
}
int main(void){
    k6_api_t api={0};
    api.level=2;api.fd_read=rfread;api.fd_write=rfwrite;
    api.key_down=key;api.delay_us=delay;api.say=say;

    reset(0);
    assert(k6_main(&api)==1 && writes51==2 && writes33==2
           && delay_count==8 && reports==3);
    unchanged();
    reset(1);assert(k6_main(&api)==-5);unchanged();
    reset(2);assert(k6_main(&api)==-5);unchanged();
    reset(3);assert(k6_main(&api)==-5 && writes51==2 &&
                    r51==init51);unchanged();
    reset(4);assert(k6_main(&api)==0 && delay_count==0);unchanged();
    reset(5);assert(k6_main(&api)==-6);unchanged();
    reset(6);assert(k6_main(&api)==-2);unchanged();
    reset(7);assert(k6_main(&api)==-2);unchanged();
    reset(8);assert(k6_main(&api)==-7 && r33==0x9000);
    reset(14);assert(k6_main(&api)==-5 && writes51==2);unchanged();
    reset(15);assert(k6_main(&api)==-5 && writes33==2);unchanged();
    /* These are a hardware safety transition, not operator abort. */
    reset(9);assert(k6_main(&api)==-4 && cnt>=2);unchanged();
    reset(10);assert(k6_main(&api)==-4 && cnt>=2);unchanged();
    reset(0);api.level=1;assert(k6_main(&api)==-3 && !writes33);unchanged();
    api.level=2;
    reset(0);chip=0x4819;assert(k6_main(&api)==-3 && !writes33);unchanged();
    reset(0);r51=0x9036;assert(k6_main(&api)==-4 && !writes33);
    reset(0);r33=0x9100;assert(k6_main(&api)==-4 && !writes33);
    reset(0);r34=13;assert(k6_main(&api)==-4 && !writes33);
    reset(0);pupdr=0x80;assert(k6_main(&api)==-4 && !writes33);
    reset(0);moder=4;assert(k6_main(&api)==-4 && !writes33);unchanged();
    reset(0);apb=1u<<18;assert(k6_main(&api)==-4 && !writes33);unchanged();
    reset(0);ahb=dma=1;assert(k6_main(&api)==-4 && !writes33);unchanged();
    reset(0);r30=0xc1fe;assert(k6_main(&api)==-4 && !writes33);unchanged();
    reset(0);r36=0xa2;assert(k6_main(&api)==-4 && !writes33);unchanged();
    return 0;
}
''')
    exe=tmp_path/"gp0sel-mock"
    subprocess.run(["cc","-std=c99","-Wall","-Wextra","-Werror","-DGP0_TEST",
                    "-I",str(ROOT),str(harness),str(SRC),"-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)

@pytest.mark.skipif(not all(shutil.which(x) for x in
                            ("clang","ld.lld","llvm-objcopy","llvm-nm")),
                    reason="ARM toolchain required")
def test_selector_module_arm_image():
    from modem import k6mod
    code,entry=k6mod.build(str(SRC))
    assert 0<=entry<len(code)<2048
