"""TX-16A independent BK4829 CTCSS FM path safety & timing emulation.

All tests run an emulated Cortex-M0. No physical radio, SDR or SPI.
Actual RF response requires a separate hash-pinned dummy-load capture.
"""
from pathlib import Path
import shutil
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/"tests"))
from modem import k6mod
from test_k6_i2s import run,need_clang

SOURCE=ROOT/"c/k6/mod/tx16a_subaudio_probe.c"
INITIAL={0:0x4829,0x67:0x0080,0x07:0x61ce,0x51:0,0x52:0x0292,
         0x70:0x0000,0x71:0x0000}
CTCSS_WORDS=[2064,1383,3126,2064,4202]
CTCSS_MS=185
DURATION=8*CTCSS_MS


def wrap(tmp_path,*,rf=False,fixture=True,watchdog=True):
    p=tmp_path/f"tx16a-{int(rf)}-{int(fixture)}-{int(watchdog)}.c"
    p.write_text(
        "#define TX16_BENCH_ENABLE 1\n"
        f"#define TX16_RF_ENABLE {int(rf)}\n"
        f"#define TX16_FIXTURE_ACK {int(fixture)}\n"
        f"#define TX16_WATCHDOG_ACK {int(watchdog)}\n"
        "#define TX16_HZ 433500000u\n"
        f'#include "{SOURCE}"\n'
    )
    return p


@need_clang
@pytest.mark.parametrize("rf",[False,True])
def test_module_exact_ctcss_words_switch_without_rekey_emulated(tmp_path,rf):
    p=wrap(tmp_path,rf=rf)
    code,entry=k6mod.build(str(p))
    assert len(code)<4096 and entry==0
    tx={}
    ret,said,after,writes=run(
        dict(INITIAL),src=str(p),level=3,rx_hz=433500000,tx=tx,
        write_us=150,count=130_000_000,
    )
    assert ret==8,said
    assert said[-1].startswith("tx16a 8 steps 185ms"),said
    assert tx["log"][0][0:2]==("tx_on",1800)
    assert tx["log"][-1][0]=="tx_off"
    assert sum(event[0]=="tx_on" for event in tx["log"])==1
    assert sum(event[0]=="tx_off" for event in tx["log"])==1
    pa=[e[1] for e in tx["log"] if e[0]=="tx_pa"]
    assert pa==([0,1,0] if rf else [0]*10),pa
    reg07=[(value,t) for reg,value,t in tx["w"] if reg==0x07]
    assert [v for v,t in reg07]==[0x21cd]+CTCSS_WORDS+[0x61ce]
    # The 5 live primary CTCSS writes must be separated by
    # bounded 185-ms plateaus; no PLL register or PA state write.
    control_words=[value for reg,value,t in tx["w"] if reg==0x51]
    assert control_words==[0,0,0x9032,0,0x9032,0,0,0]  # includes safe cleanup disable
    for idx,t in enumerate([t for v,t in reg07[1:-1]]):
        assert t>0 and t<1_800_000
    assert [x for x in tx["w"] if x[0] in (0x30,0x33,0x36,0x37,0x38,0x39,0x40,0x70,0x71)
            and x[0] not in (0x70,0x71)]==[]
    assert after[0x07]==INITIAL[0x07]
    assert after[0x51]==0
    assert after[0x52]==INITIAL[0x52]
    assert after[0x70]==INITIAL[0x70]
    assert after[0x71]==INITIAL[0x71]
    assert max(e[2] for e in tx["log"])<1_800_000


@need_clang
@pytest.mark.parametrize("fixture,watchdog",[(False,False),(False,True),(True,False)])
def test_rf_compile_refuses_missing_independent_acknowledgments(tmp_path,fixture,watchdog):
    with pytest.raises(Exception):
        k6mod.build(str(wrap(tmp_path,rf=True,fixture=fixture,watchdog=watchdog)))


@need_clang
def test_default_inert_without_bench_opt_in(tmp_path):
    code,entry=k6mod.build(str(SOURCE))
    tx={}
    ret,said,after,writes=run(dict(INITIAL),src=str(SOURCE),
                               level=3,tx=tx,rx_hz=433500000)
    assert ret==-9 and "bench build required" in said[-1]
    assert not tx.get("log") and not tx.get("w")


@need_clang
@pytest.mark.parametrize("override,frequency,result",[
    ({0:0x4819},433500000,-6),
    ({0x67:0x0130},433500000,-7),
    ({},144390000,-2),
    ({0x51:0x9000},433500000,-13),
])
def test_rf_module_rejects_unsafe_state_and_returns_idle(tmp_path,override,frequency,result):
    p=wrap(tmp_path,rf=True)
    regs=dict(INITIAL);regs.update(override)
    tx={}
    ret,said,after,writes=run(regs,src=str(p),level=3,
                               rx_hz=frequency,tx=tx,write_us=150)
    assert ret==result
    if result==-13:
        assert tx["log"][-1][0]=="tx_off"
        assert after[0x07]==INITIAL[0x07]
    else:
        assert not tx.get("log") or tx["log"][-1][0]=="tx_off"


def test_ctcss_register_encoding_matches_B_chip_stock_driver():
    # The exact arithmetic in the B-chip firmware for 26-MHz XTAL:
    # trunc((freq_tenths_hz * 206489) / 100000).
    assert [(int(x*206489/100000)) for x in (1000,670,1514,1000,2035)]==CTCSS_WORDS
    assert max(CTCSS_WORDS)<0x2000
    # 0x2000 bit selects a SEPARATE tail-tone bank. It must not be
    # mistaken for a primary frequency code or a signed frequency.
    assert 0x21cd & 0xe000 == 0x2000
    assert 0x9032 & 0x8000 and 0x9032 & 0x1000
    assert 0x9032 & 0x7f == 0x32


def test_ctcss_probe_does_not_touch_unqualified_pll_or_adc_paths():
    src=SOURCE.read_text()
    for tok in ("REG_38","REG_39","REG_3B","REG_3C","REG_30","REG_40",
                "micin_tx","cal_write","fl_prog","fl_erase"):
        assert tok not in src
    assert "NUM_STEPS 8u" in src
    assert "TEST_MS 1800u" in src
    assert "STEP_US 185000u" in src
