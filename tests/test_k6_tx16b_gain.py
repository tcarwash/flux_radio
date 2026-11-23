"""TX-16B B-chip dynamic CTCSS gain: PA-safe Cortex-M0 & RF-only analysis.

The actual physical test is optional; no radio writes here.
"""
from pathlib import Path
import sys

import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests"),str(ROOT/"tools")]
from modem import k6mod
from test_k6_i2s import run,need_clang
from k6_tx16b_gain_rf_analyze import (
    GAIN,LIMITS,STEP_S,GAIN as GAIN_WORDS,
    measure_windows,qualify,
)
from k6_tx16a_subaudio_rf_analyze import detect_pa_rise,FIRST_S
from k6_tx_tone_rf_analyze import FS_PROC

SOURCE=ROOT/"c/k6/mod/tx16b_ctcss_gain.c"
INITIAL={0:0x4829,0x67:0x0080,0x07:0x61ce,0x51:0,0x52:0x0292,
         0x70:0,0x71:0}


def wrapper(tmp_path,rf=False,fixture=True,watchdog=True):
    p=tmp_path/f"gain-{rf}-{fixture}-{watchdog}.c"
    p.write_text(
        "#define TX16B_BENCH_ENABLE 1\n"
        f"#define TX16B_RF_ENABLE {int(rf)}\n"
        f"#define TX16B_FIXTURE_ACK {int(fixture)}\n"
        f"#define TX16B_WATCHDOG_ACK {int(watchdog)}\n"
        "#define TX16B_HZ 433500000u\n"
        f'#include "{SOURCE}"\n')
    return p


@need_clang
@pytest.mark.parametrize("rf",[False,True])
def test_module_gain_ladder_exact_register_writes_and_restoration(tmp_path,rf):
    p=wrapper(tmp_path,rf=rf)
    code,entry=k6mod.build(str(p))
    assert entry==0 and len(code)<4096
    tx={}
    ret,said,after,writes=run(
        dict(INITIAL),src=str(p),level=3,rx_hz=433500000,
        tx=tx,write_us=160,count=125_000_000)
    assert ret==8 and said[-1].startswith("tx16b 8 CTCSS gain steps")
    assert tx["log"][0][:2]==("tx_on",1800)
    assert tx["log"][-1][0]=="tx_off"
    assert [x[1] for x in tx["log"] if x[0]=="tx_pa"]==(
        [0,1,0] if rf else [0]*10
    )
    gain_writes=[v for reg,v,t in tx["w"] if reg==0x51]
    assert gain_writes==[0]+[
        (0x9000|gain) if gain else 0 for gain in GAIN
    ]+[0,0]
    reg07=[v for reg,v,t in tx["w"] if reg==0x07]
    assert reg07==[2064,0x61ce]
    assert all(reg not in (0x30,0x33,0x36,0x37,0x38,0x39,0x40)
               for reg,val,t in tx["w"])
    for reg in (0x07,0x51,0x52,0x70,0x71):
        assert after[reg]==INITIAL[reg]
    assert tx["log"][-1][2] < 1_800_000


@need_clang
@pytest.mark.parametrize("fixture,watchdog",[(False,False),(False,True),(True,False)])
def test_compile_requires_two_independent_rf_acknowledgments(tmp_path,fixture,watchdog):
    with pytest.raises(Exception):
        k6mod.build(str(wrapper(tmp_path,rf=True,fixture=fixture,watchdog=watchdog)))


@need_clang
def test_inert_default():
    tx={}
    ret,said,after,writes=run(dict(INITIAL),src=str(SOURCE),level=3,
                               rx_hz=433500000,tx=tx)
    assert ret==-9 and "bench image" in said[-1]
    assert not tx.get("log") and not writes


@need_clang
@pytest.mark.parametrize("override,frequency,result",[
    ({0:0x4819},433500000,-6),
    ({0x67:0x0140},433500000,-7),
    ({},144390000,-2),
    ({0x51:0x9032},433500000,-13),
])
def test_refuse_unsafe_chip_freq_squelch_or_foreign_ctcss(tmp_path,override,frequency,result):
    tx={};regs=dict(INITIAL);regs.update(override)
    ret,said,after,writes=run(regs,src=str(wrapper(tmp_path,rf=True)),level=3,
                               rx_hz=frequency,tx=tx,write_us=160)
    assert ret==result
    if result==-13:
        assert tx["log"][-1][0]=="tx_off"
        assert after[0x51]==override[0x51]


def synthetic_gain_deviation(*,responsive=True):
    fs=FS_PROC
    t=FIRST_S+np.arange(round(1.9*fs))/fs
    onset=.807
    rng=np.random.default_rng(83)
    f=450+rng.normal(0,10,len(t))
    amp=np.full(len(t),.10)
    amp[(t>=onset)&(t<onset+8*STEP_S)]=6.
    for i,gain in enumerate(GAIN):
        if not gain:continue
        mask=(t>=onset+i*STEP_S)&(t<onset+(i+1)*STEP_S)
        deviation=12*gain if responsive else 400
        f[mask]+=deviation*np.sin(2*np.pi*100*(t[mask]-onset-i*STEP_S))
    return f,amp


def test_synthetic_dynamic_fm_gain_ladder_passes():
    f,amp=synthetic_gain_deviation()
    pa=detect_pa_rise(amp)
    reg=measure_windows(f,pa["pa_rise_s"])
    verdict=qualify(reg,pa)
    assert verdict["verdict"]=="dynamic_ctcss_fm_gain_confirmed"
    assert verdict["gain64_over_gain8_deviation_ratio"]>6
    assert verdict["gain32_duplicate_relative_difference"]<.05


def test_constant_ctcss_amp_must_not_count_as_dynamic_gain():
    f,amp=synthetic_gain_deviation(responsive=False)
    pa=detect_pa_rise(amp)
    q=qualify(measure_windows(f,pa["pa_rise_s"]),pa)
    assert q["verdict"]=="inconclusive"
    assert q["gain64_over_gain8_deviation_ratio"]<1.1


def test_offline_analyzer_never_controls_radio():
    t=(ROOT/"tools/k6_tx16b_gain_rf_analyze.py").read_text()
    for forbidden in ("RtlCapture(", "open_port(", "run_module(",
                      "mutate_library(", "import serial", "tx_on("):
        assert forbidden not in t
    assert LIMITS["minimum_top_to_bottom_gain_ratio"]==2.5


@pytest.mark.parametrize("run",("01","02"))
def test_physical_riq_if_available(run):
    file=Path.home()/(
        "flux-bench/tx-injection-20261122/tone-oscillator/"
        f"tx16b-gain-run{run}.npy")
    if not file.exists():pytest.skip("TX16B physical RF not yet captured")
    from k6_tx16b_gain_rf_analyze import analyze_file
    r=analyze_file(file)
    q=r["qualification"]
    assert q["verdict"]=="dynamic_ctcss_fm_gain_confirmed"
    assert q["gain32_duplicate_relative_difference"]<.001
    assert q["gain64_over_gain8_deviation_ratio"]>3
    assert q["distinct_steps_with_ten_percent_minimum"]==4
    assert q["mostly_monotone"] and q["enabled_tone_frequency_correct"]
