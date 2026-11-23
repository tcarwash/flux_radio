"""TX16G burst-write raw 23-bit DCS serializer: Cortex M0 & synthetic RF.

This test intentionally cannot claim 48-ms source updates are reliable;
only ~6.5 serial bits occupy that dwell, and 23bit cyclic phase search
can falsely classify small excerpts.
"""
from pathlib import Path
import sys
import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests"),str(ROOT/"tools")]
from modem import k6mod
from test_k6_i2s import run,need_clang
from k6_tx16g_dynamic_raw23_analyze import (
    BAUD,WORDS,EXPECT,DURATIONS,FIRST_S,FS_PROC,
    layout,score_f,evaluate,LIMITS
)
from k6_tx16f_raw_dcs_rf_analyze import bits
SOURCE=ROOT/"c/k6/mod/tx16g_dynamic_raw23.c"
REG={0:0x4829,0x67:0x0080,0x07:0,0x08:0,0x51:0,
     0x52:0x0292,0x70:0,0x71:0}
LOW=(0x0813,0x0a77,0x0a48)
HIGH=(0x8763,0x82ea,0x80f4)

def wrapper(tmp_path,*,rf=False,fixture=True,watchdog=True):
    p=tmp_path/f"tx16g-{rf}-{fixture}-{watchdog}.c"
    p.write_text(
        "#define K6_MODULE_LEVEL 3\n"
        "#define TX16G_BENCH_ENABLE 1\n"
        f"#define TX16G_RF_ENABLE {int(rf)}\n"
        f"#define TX16G_FIXTURE_ACK {int(fixture)}\n"
        f"#define TX16G_WATCHDOG_ACK {int(watchdog)}\n"
        "#define TX16G_HZ 433500000u\n"
        f'#include "{SOURCE}"\n')
    return p

@need_clang
@pytest.mark.parametrize("rf",[False,True])
def test_hardware_compiled_word_rate_source_program_exact(tmp_path,rf):
    p=wrapper(tmp_path,rf=rf)
    code,entry=k6mod.build(str(p))
    assert entry==0 and len(code)<4096
    tx={}
    ret,said,after,writes=run(dict(REG),src=str(p),level=3,
                               rx_hz=433500000,tx=tx,
                               write_us=150,count=150_000_000)
    assert ret==11,said
    assert said[-1].startswith("tx16g dynamic raw23 n=11")
    assert tx["log"][0][:2]==("tx_on",1800)
    assert tx["log"][-1][0]=="tx_off"
    assert [x[1] for x in tx["log"] if x[0]=="tx_pa"]==(
        [0,1,0] if rf else [0,0])
    assert [v for reg,v,t in tx["w"] if reg==0x08]==[
        z for i in EXPECT for z in (LOW[i],HIGH[i])
    ]
    assert [v for reg,v,t in tx["w"] if reg==0x51]==[
        0]+[0x8032]*11+[0,0,0]
    assert [v for reg,v,t in tx["w"] if reg==0x07]==[0x0ad7]
    assert tx["log"][-1][2]<1_800_000
    assert all(reg not in (0x30,0x33,0x36,0x37,0x38,0x39,0x40,0x5f)
               for reg,v,t in tx["w"])
    for r in (0x51,0x52,0x70,0x71): assert after[r]==REG[r]

@need_clang
@pytest.mark.parametrize("fixture,watchdog",[(False,True),(True,False),(False,False)])
def test_compile_RF_acknowledgements_necessary(tmp_path,fixture,watchdog):
    with pytest.raises(Exception):
        k6mod.build(str(wrapper(tmp_path,rf=True,
                                fixture=fixture,watchdog=watchdog)))

@need_clang
def test_inert_source_is_non_keyed():
    tx={}
    ret,said,after,writes=run(dict(REG),src=str(SOURCE),
                               level=3,rx_hz=433500000,tx=tx)
    assert ret==-9 and not tx.get("log")

@need_clang
@pytest.mark.parametrize("over,hz,want",[
    ({0:0x4819},433500000,-6),
    ({0x67:0x0140},433500000,-7),
    ({},144390000,-2),
    ({0x51:0x8032},433500000,-13),
])
def test_unsafe_state_refused_and_cleanup(tmp_path,over,hz,want):
    regs=dict(REG);regs.update(over);tx={}
    ret,said,after,writes=run(regs,src=str(wrapper(tmp_path,rf=True)),
                              level=3,rx_hz=hz,tx=tx,write_us=150)
    assert ret==want
    if want==-13:
        assert tx["log"][-1][0]=="tx_off"

def synth(*,repeat_first_word=False,noise=20,seed=73):
    rng=np.random.default_rng(seed)
    onset=.811
    t=FIRST_S+np.arange(int(1.9*FS_PROC))/FS_PROC
    f=np.full(len(t),390.)+rng.normal(0,noise,len(t))
    begin,states,end=layout(onset)
    for j,(a,b) in enumerate(states):
        mask=(t>=a)&(t<b)
        t1=t[mask]
        code=0 if repeat_first_word else EXPECT[j]
        phase=np.array([3.25,13.1,10.7,2.4,18.5,4.3,15.7,
                        5.0,13.0,1.5,21.0])[j]
        idx=np.floor((t1*BAUD+phase)%23).astype(int)
        f[mask]+=600*-1*bits(WORDS[code],"lsb")[idx]
    return f,onset

def test_schedule_and_available_bit_budget():
    assert len(DURATIONS)==11
    assert DURATIONS[:3]==(.240,.220,.220)
    assert DURATIONS[3:7]==(.105,)*4
    assert DURATIONS[7:]==(.048,)*4
    assert 0.045*BAUD<7
    assert .105*BAUD>14
    start,states,end=layout(.81)
    assert end[1]-.81<1.45

def test_synthetic_full_and_105ms_heldout_verified():
    f,onset=synth()
    score=score_f(f,onset)
    out=evaluate(score,{"pa_duration_s":1.4})
    assert score["pilot"]["order"]=="lsb"
    assert score["pilot"]["sign"]==-1
    assert out["verdict"]=="live_raw23_updates_at_105ms_qualified",out
    assert out["full_220ms_correct"]==2
    assert out["partial_105ms_correct"]>=3
    assert out["fast_48ms_NOT_in_acceptance_criteria"]

def test_unmodified_pilot_codeword_fails_continuous_payload():
    f,onset=synth(repeat_first_word=True)
    q=evaluate(score_f(f,onset),{"pa_duration_s":1.4})
    assert q["verdict"]!="live_raw23_updates_at_105ms_qualified"

def test_scorer_is_read_only_and_fast_48ms_scored_as_exploratory():
    src=(ROOT/"tools/k6_tx16g_dynamic_raw23_analyze.py").read_text()
    for tok in ("RtlCapture(","run_module(","open_port(","import serial",
                "mutate_library("):
        assert tok not in src
    assert LIMITS["partial105_required"]==3
    assert "fast_48ms_NOT_in_acceptance_criteria=True" in src

@pytest.mark.parametrize("run",("01","02"))
def test_actual_RF_when_available(run):
    path=Path.home()/(
        "flux-bench/tx-injection-20261122/tone-oscillator/"
        f"tx16g-dynamic-run{run}.npy")
    if not path.exists():pytest.skip("TX16G physical trial not yet emitted")
    from k6_tx16g_dynamic_raw23_analyze import analyze_file
    a=analyze_file(path)
    assert a["source_rf_iq_sha256"]
    assert a["qualification"]["rf_and_audio_present"]
