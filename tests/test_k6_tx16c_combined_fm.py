"""TX-16C two independent RFIC FM sources, emulator and synthetic SDR controls.

No tests operate physical radio. The single physical run, if available,
is replayed only from frozen raw RF IQ.
"""
from pathlib import Path
import sys
import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests"),str(ROOT/"tools")]
from modem import k6mod
from test_k6_i2s import run,need_clang
from k6_tx16c_combined_rf_analyze import (
    SOURCE_MASK,HIGH_HZ,LOW_HZ,score_sources,qualify,
    LIMITS,STEP_S,FIRST_S,
)
from k6_tx16a_subaudio_rf_analyze import detect_pa_rise
from k6_tx_tone_rf_analyze import FS_PROC

SOURCE=ROOT/"c/k6/mod/tx16c_combined_fm_probe.c"
REG={0:0x4829,0x67:0x0080,0x07:0x61ce,0x51:0,0x52:0x0292,
     0x70:0,0x71:0}


def wrapper(tmp_path,rf=False,fixture=True,watchdog=True):
    p=tmp_path/f"tx16c-{rf}-{fixture}-{watchdog}.c"
    p.write_text(
        "#define TX16C_BENCH_ENABLE 1\n"
        f"#define TX16C_RF_ENABLE {int(rf)}\n"
        f"#define TX16C_FIXTURE_ACK {int(fixture)}\n"
        f"#define TX16C_WATCHDOG_ACK {int(watchdog)}\n"
        "#define TX16C_HZ 433500000u\n"
        f'#include "{SOURCE}"\n'
    )
    return p


@need_clang
@pytest.mark.parametrize("rf",[False,True])
def test_joint_transmitter_program_sequence_single_tx_restore(tmp_path,rf):
    p=wrapper(tmp_path,rf=rf)
    code,entry=k6mod.build(str(p))
    assert entry==0 and len(code)<4096
    tx={}
    ret,said,after,writes=run(
        dict(REG),src=str(p),level=3,rx_hz=433500000,tx=tx,
        write_us=160,count=130_000_000
    )
    assert ret==8,said
    assert said[-1].startswith("tx16c 8 steps"),said
    assert tx["log"][0][:2]==("tx_on",1800)
    assert tx["log"][-1][0]=="tx_off"
    assert sum(s[0]=="tx_on" for s in tx["log"])==1
    assert sum(s[0]=="tx_off" for s in tx["log"])==1
    assert [s[1] for s in tx["log"] if s[0]=="tx_pa"]==(
        [0,1,0] if rf else [0]*10
    )
    h=[v for reg,v,t in tx["w"] if reg==0x70]
    assert h[:9]==[0]+[0,0x9800,0x9800,0,0x9800,0x9800,0,0]
    assert h[-1]==0
    low=[v for reg,v,t in tx["w"] if reg==0x51]
    assert low[:9]==[0]+[0,0,0x9032,0x9032,0x9032,0,0,0]
    assert low[-2:]==[0,0] # cleanup and exact restore
    reg07=[v for reg,v,t in tx["w"] if reg==0x07]
    assert reg07==[0x21cd,2064,2064,2064,0x61ce]
    assert [v for reg,v,t in tx["w"] if reg==0x71]==[11356,0]
    assert all(reg not in (0x30,0x33,0x36,0x37,0x38,0x39,0x40)
               for reg,v,t in tx["w"])
    for reg in (0x07,0x51,0x52,0x70,0x71):
        assert after[reg]==REG[reg]
    assert tx["log"][-1][2]<1_800_000


@need_clang
@pytest.mark.parametrize("fixture,watchdog",[(False,False),(False,True),(True,False)])
def test_both_rf_acknowledgements_required(tmp_path,fixture,watchdog):
    with pytest.raises(Exception):
        k6mod.build(str(wrapper(tmp_path,rf=True,fixture=fixture,watchdog=watchdog)))


@need_clang
def test_default_build_is_inert():
    ret,said,after,writes=run(dict(REG),src=str(SOURCE),level=3,rx_hz=433500000)
    assert ret==-9 and "bench required" in said[-1]
    assert not writes


@need_clang
@pytest.mark.parametrize("regs,frequency,result",[
    ({0:0x4819},433500000,-6),
    ({0x67:0x0140},433500000,-7),
    ({},144390000,-2),
    ({0x51:0x9000},433500000,-13),
])
def test_module_rejects_wrong_state_and_restores(tmp_path,regs,frequency,result):
    r=dict(REG);r.update(regs)
    tx={}
    ret,said,after,writes=run(r,src=str(wrapper(tmp_path,rf=True)),
                               level=3,rx_hz=frequency,tx=tx,write_us=160)
    assert ret==result
    if result==-13:
        assert tx["log"][-1][0]=="tx_off"
        assert after[0x51]==r[0x51]


def synth_source_f(*,joint=True,seed=22):
    fs=FS_PROC
    t=FIRST_S+np.arange(int(round(1.9*fs)))/fs
    onset=.805
    signal=np.random.default_rng(seed).normal(0,18,len(t))+490+2.5*(t-1)
    amplitude=np.full(len(t),.1)
    on=(t>=onset)&(t<onset+8*STEP_S)
    amplitude[on]=5.
    for i,m in enumerate(SOURCE_MASK):
        left=onset+i*STEP_S;right=left+STEP_S
        mask=(t>=left)&(t<right)
        if m&1:
            signal[mask]+=1100*np.sin(2*np.pi*HIGH_HZ*(t[mask]-left)+.2)
        if m&2 and (joint or not m&1):
            signal[mask]+=560*np.sin(2*np.pi*LOW_HZ*(t[mask]-left)+.5)
    return signal,amplitude,onset


def test_synthetic_fm_superposition_positive():
    f,amp,onset=synth_source_f()
    pa=detect_pa_rise(amp)
    result=qualify(score_sources(f,FIRST_S,pa["pa_rise_s"]),pa)
    assert result["verdict"]=="simultaneous_independent_fm_confirmed",result
    assert all(.9<x<1.1 for x in result["high_deviation_joint_to_solo_ratios"])
    assert all(.9<x<1.1 for x in result["low_deviation_joint_to_solo_ratios"])
    assert result["independent_gating_confirmed"]


def test_synthetic_tone_source_incompatible_combination_fails():
    f,amp,onset=synth_source_f(joint=False)
    pa=detect_pa_rise(amp)
    q=qualify(score_sources(f,FIRST_S,pa["pa_rise_s"]),pa)
    assert q["verdict"]=="inconclusive"
    assert not q["joint_amplitudes_plausible_linear_superposition"]


def test_source_is_not_unbounded_or_io_enabled():
    s=SOURCE.read_text()
    assert "#define NUM_STEPS 8u" in s
    assert "#define WATCHDOG_MS 1800u" in s
    assert "#define STEP_US 185000u" in s
    executable="\n".join(line for line in s.splitlines()
                         if not line.strip().startswith(("*","/*")))
    for danger in ("REG_38","REG_39","micin_tx","fl_erase","fl_prog","cal_write"):
        assert danger not in executable
    scorer=(ROOT/"tools/k6_tx16c_combined_rf_analyze.py").read_text()
    for unsafe in ("RtlCapture(", "run_module(", "open_port(", "import serial"):
        assert unsafe not in scorer


@pytest.mark.parametrize("run",("01","02"))
def test_physical_combined_rf_capture_if_available(run):
    p=Path.home()/(
        "flux-bench/tx-injection-20261122/tone-oscillator/"
        f"tx16c-combined-run{run}.npy")
    if not p.exists():pytest.skip("TX16C physical combination not yet emitted")
    from k6_tx16c_combined_rf_analyze import analyze_file
    r=analyze_file(p)
    assert r["qualification"]["verdict"]=="simultaneous_independent_fm_confirmed",r
    for key in ("high_deviation_joint_to_solo_ratios",
                "low_deviation_joint_to_solo_ratios"):
        assert all(.99 < v < 1.01 for v in r["qualification"][key])
    assert r["qualification"]["all_enabled_tone_frequency_estimates_match"]
    assert r["qualification"]["independent_gating_confirmed"]
