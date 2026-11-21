"""Slow GP0 scope module safety and Hantek raw-code analyzer tests."""
import csv
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "c/k6/mod/gp0scope.c"
sys.path.insert(0, str(ROOT / "tools"))
from k6_gp0_scope import FIELDS, analyze, read_trace


def test_hantek_raw_tracking_but_never_voltage_clearance():
    a = [80 if (i // 20) % 2 == 0 else 180 for i in range(800)]
    b = [126] * 3 + [112 + (v - 80) // 2 for v in a[:-3]]
    report = analyze(a, b)
    assert report["raw_levels_track"]
    assert report["best_positive_correlation"] >= .99
    assert report["best_lag_samples_nominal"] == 3
    assert report["ch1_mcu_pb1"]["level_transitions"] >= 30
    assert not report["voltage_calibrated"]
    assert not report["rfic_output_high_impedance_proven"]
    assert not report["gate_a_cleared"]
    assert not report["rf_modulation_proven"]


def test_missing_signal_is_inconclusive():
    a = [130] * 800
    b = [130] * 800
    report = analyze(a, b)
    assert not report["raw_levels_track"]
    assert report["best_positive_correlation"] is None
    assert report["best_lag_samples_nominal"] is None


def test_inverted_channel_does_not_pass():
    a = [80 if (i // 20) % 2 == 0 else 180 for i in range(800)]
    b = [255 - v for v in a]
    assert not analyze(a, b)["raw_levels_track"]


def test_csv_valid_and_reject_discontinuities(tmp_path):
    path = tmp_path / "trace.csv"
    def output(rows):
        with path.open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(FIELDS)
            w.writerows(rows)
    rows = [[i, f"{i/1000:.3f}", 80 + (i % 2) * 100, 60 + (i % 2) * 80]
            for i in range(300)]
    output(rows)
    a, b = read_trace(path)
    assert len(a) == len(b) == 300
    rows[199][0] = 202
    output(rows)
    with pytest.raises(ValueError, match="Discontinuity"):
        read_trace(path)
    rows[199][0] = 199
    rows[200][2] = 275
    output(rows)
    with pytest.raises(ValueError, match="uncalibrated"):
        read_trace(path)
    rows[200][2] = 80
    rows[201][1] = "nan"
    output(rows)
    with pytest.raises(ValueError, match="Discontinuity"):
        read_trace(path)


@pytest.mark.skipif(not shutil.which("cc"), reason="C compiler required")
def test_scope_module_c_safety(tmp_path):
    harness = tmp_path / "gp0scope-mock.c"
    harness.write_text(r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
#include "c/k6/k6_mod.h"
extern int k6_main(const k6_api_t *);
static uint32_t moder,pulls,ahb,apb,dma;
static uint16_t r33,r34,r51,r30,r36,chip;
static unsigned fault,ticks,writes,reports;
uint32_t rd(uint32_t a) {
    switch(a){
    case 0x48000400u:return moder;
    case 0x4800040cu:return pulls;
    case 0x48000410u:return ((pulls&12u)==4u)?2u:0u;
    case 0x40021014u:return ahb;
    case 0x40021018u:return apb;
    case 0x40020008u:return dma;
    default: assert(0);return 0;
    }
}
void wr(uint32_t a,uint32_t v){
    assert(a==0x4800040cu);
    assert((v&~12u)==(pulls&~12u));
    assert(r33&0x100u); /* Never change PB1 pulls with RFIC GP0 output on. */
    pulls=v;
}
int power_off(void){return fault==5 && ticks>=6;}
static int key(void){return fault==4 && ticks>=6;}
static void delay(uint32_t us){assert(us==5000u);++ticks;}
static void say(const char *s){
    assert(strlen(s)<45 && !strncmp(s,"gp0scope ",9));++reports;
}
static uint16_t rfread(uint8_t r){
    switch(r){
    case 0x00u:return chip;
    case 0x30u:return fault==6 && ticks>=6 ? 0xc1feu:r30;
    case 0x36u:return r36;
    case 0x33u:return r33;
    case 0x34u:return r34;
    case 0x51u:return fault==7 && ticks>=5 ? r51^1u:r51;
    case 0x0au:return fault==3 && ticks>=5 ? 0u:
                     (pulls&12u)==4u?1u:0u;
    default:assert(0);return 0;
    }
}
static int rfwrite(uint8_t r,uint16_t v){
    assert(r==0x33u && (v==0x9000u || v==0x9100u));
    ++writes;
    if(v==0x9000u)assert((pulls&12u)==0u);
    r33=v;
    if((fault==1 && v==0x9100u)||(fault==2 && v==0x9000u))return -1;
    return 0;
}
static void reset(unsigned f){
    fault=f;ticks=writes=reports=0;moder=ahb=apb=dma=0;pulls=0x80;
    r33=0x9000;r34=0;r51=0x9037;r30=0xbff1;r36=0x22;chip=0x4829;
}
static void unchanged(void){assert(r33==0x9000u && pulls==0x80u);}
int main(void){
    k6_api_t a={0};a.level=2;a.fd_read=rfread;a.fd_write=rfwrite;
    a.key_down=key;a.delay_us=delay;a.say=say;
    reset(0);assert(k6_main(&a)==1 && ticks==128 && writes==2 && reports==3);unchanged();
    reset(1);assert(k6_main(&a)==-5 && writes==2);unchanged();
    reset(2);assert(k6_main(&a)==-7);assert((pulls&12u)==0u);
    reset(3);assert(k6_main(&a)==-6);unchanged();
    reset(4);assert(k6_main(&a)==-2);unchanged();
    reset(5);assert(k6_main(&a)==-2);unchanged();
    reset(6);assert(k6_main(&a)==-4);unchanged();
    reset(7);assert(k6_main(&a)==-7);unchanged(); /* unrelated REG51 disturbance is a restore fault */
    reset(0);chip=0x4819;assert(k6_main(&a)==-3 && !writes);
    reset(0);r34=1;assert(k6_main(&a)==-4 && !writes);
    reset(0);r51=0xd037;assert(k6_main(&a)==-4 && !writes);
    reset(0);r33=0x9100;assert(k6_main(&a)==-4 && !writes);
    reset(0);pulls=0x84;assert(k6_main(&a)==-4 && !writes);
    reset(0);moder=4;assert(k6_main(&a)==-4 && !writes);
    reset(0);apb=1u<<18;assert(k6_main(&a)==-4 && !writes);
    reset(0);ahb=dma=1;assert(k6_main(&a)==-4 && !writes);
    reset(0);r30=0xc1fe;assert(k6_main(&a)==-4 && !writes);
    reset(0);r36=0xa2;assert(k6_main(&a)==-4 && !writes);
    reset(0);a.level=1;assert(k6_main(&a)==-3 && !writes);
    return 0;
}
''')
    executable = tmp_path / "scope-mock"
    subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                    "-DGP0_TEST", "-I", str(ROOT), str(harness), str(SRC),
                    "-o", str(executable)], check=True)
    subprocess.run([str(executable)], check=True)


@pytest.mark.skipif(not all(shutil.which(x) for x in
                            ("clang", "ld.lld", "llvm-objcopy", "llvm-nm")),
                    reason="ARM toolchain required")
def test_gp0scope_arm_image():
    from modem import k6mod
    code, entry = k6mod.build(str(SRC))
    assert 0 <= entry < len(code) < 2048
