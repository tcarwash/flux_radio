"""TX16H global bit-phase prospective test: C module emulation + synthetic RF.

Fixed 48ms decisions are made from one pilot phase; no short-word
cyclic phase search or train-on-test. Physical captures optional until
the new radio waveform is emitted.
"""
from pathlib import Path
import sys

import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests"),str(ROOT/"tools")]
from modem import k6mod
from test_k6_i2s import run,need_clang
from k6_tx16f_raw_dcs_rf_analyze import golay23,bits
from k6_tx16h_global_bitclock_analyze import (
    WORDS,EXPECT,DURATIONS,BAUD,FIRST_S,FS_PROC,layout,score_f,
    qualification,source_at,LIMITS,
)

SOURCE=ROOT/"c/k6/mod/tx16h_global_bitclock.c"
REGS={0:0x4829,0x67:0x0080,0x07:0,0x51:0,
      0x52:0x0292,0x70:0,0x71:0,0x08:0}
LOWS=(0x0813,0x0a77,0x0a48,0x0b33,0x0cd2)
HIGHS=(0x8763,0x82ea,0x80f4,0x85b1,0x83da)

def wrapper(tmp_path,rf=False,load=True,watchdog=True):
    p=tmp_path/f"tx16h-{rf}-{load}-{watchdog}.c"
    p.write_text(
        "#define K6_MODULE_LEVEL 3\n"
        "#define TX16H_BENCH_ENABLE 1\n"
        f"#define TX16H_RF_ENABLE {int(rf)}\n"
        f"#define TX16H_FIXTURE_ACK {int(load)}\n"
        f"#define TX16H_WATCHDOG_ACK {int(watchdog)}\n"
        "#define TX16H_HZ 433500000u\n"
        f'#include "{SOURCE}"\n'
    )
    return p

@need_clang
@pytest.mark.parametrize("rf",[False,True])
def test_source_program_and_restore_on_Cortex_M0(tmp_path,rf):
    p=wrapper(tmp_path,rf=rf)
    code,entry=k6mod.build(str(p))
    assert entry==0 and 0<len(code)<4096
    tx={}
    ret,said,after,writes=run(
        dict(REGS),src=str(p),level=3,rx_hz=433500000,
        tx=tx,write_us=150,count=150_000_000)
    assert ret==18,said
    assert said[-1]=="tx16h raw23 bitclock n=18 complete"
    assert tx["log"][0][:2]==("tx_on",1800)
    assert tx["log"][-1][0]=="tx_off"
    assert [x[1] for x in tx["log"] if x[0]=="tx_pa"]==(
        [0,1,0] if rf else [0,0])
    assert [v for reg,v,t in tx["w"] if reg==8]==[
        n for i in EXPECT for n in (LOWS[i],HIGHS[i])]
    assert [v for reg,v,t in tx["w"] if reg==0x51]==[
        0]+[0x8032]*18+[0,0,0]
    assert [v for reg,v,t in tx["w"] if reg==0x07]==[0x0ad7]
    assert all(reg not in (0x30,0x33,0x36,0x37,0x38,0x39,0x40,0x5f)
               for reg,v,t in tx["w"])
    for reg in (0x51,0x52,0x70,0x71):assert after[reg]==REGS[reg]
    assert tx["log"][-1][2]<1_800_000

@need_clang
@pytest.mark.parametrize("load,wd",[(False,True),(True,False),(False,False)])
def test_RF_compiler_guards_require_dummy_load_and_watchdog(tmp_path,load,wd):
    with pytest.raises(Exception):
        k6mod.build(str(wrapper(tmp_path,rf=True,load=load,watchdog=wd)))

@need_clang
def test_source_default_inert():
    tx={}
    ret,said,after,writes=run(dict(REGS),src=str(SOURCE),
                               level=3,rx_hz=433500000,tx=tx)
    assert ret==-9 and not tx.get("log")

@need_clang
@pytest.mark.parametrize("override,hz,result",[
    ({0:0x4819},433500000,-6),
    ({0x67:0x0140},433500000,-7),
    ({},144390000,-2),
    ({0x51:0x8032},433500000,-13),
])
def test_wrong_chip_occupied_RX_or_active_DCS_refused(tmp_path,override,hz,result):
    tx={};regs=dict(REGS);regs.update(override)
    ret,said,after,writes=run(regs,src=str(wrapper(tmp_path,rf=True)),
                              level=3,rx_hz=hz,tx=tx,write_us=150)
    assert ret==result
    if result==-13:
        assert tx["log"][-1][0]=="tx_off"

def test_new_non_Golay_words_and_timing_frozen():
    assert WORDS==(0x763813,0x2eaa77,0x0f4a48,0x5b1b33,0x3dacd2)
    assert len(EXPECT)==len(DURATIONS)==18
    assert DURATIONS[6:14]==(.048,)*8
    assert DURATIONS[14:]==(.030,)*4
    valid={golay23(i) for i in range(0x800)}
    assert all(WORDS[i] not in valid for i in (1,2,3,4))
    assert all(x&0x0800 for x in WORDS)
    assert all(w<1<<23 for w in WORDS)
    p,w,q=layout(.81)
    assert 1.45<q[1]-.81<1.65
    assert 0.03*BAUD<4.1 and 0.048*BAUD<6.5

def synth(model="global_bit_clock",*,corrupt=False,seed=140):
    rng=np.random.default_rng(seed)
    pa=.813
    t=FIRST_S+np.arange(int(1.95*FS_PROC))/FS_PROC
    f=np.full(len(t),365.,dtype=float)+rng.normal(0,24,len(t))
    first,regions,last=layout(pa)
    updates=[a for a,b in regions]
    m=(t>=regions[0][0])&(t<regions[-1][1])
    src,idx=source_at(t[m],updates,model,pilot_code_phase=11.8)
    if corrupt:
        src[:]=0  # deliberately never switches source word
    bitarr=np.stack([bits(w,"lsb") for w in WORDS])
    f[m]+=580*-1*bitarr[np.asarray(EXPECT)[src],idx]
    return f,pa

def test_synthetic_global_clock_positive_prospective():
    f,pa=synth()
    a=score_f(f,pa)
    q=qualification(a,{"pa_duration_s":1.52})
    assert q["verdict"]=="global_bit_clock_persists_through_48ms_word_updates",q
    assert a["pilot_fitted_bit_clock"]["order"]=="lsb"
    assert a["pilot_fitted_bit_clock"]["sign"]==-1
    assert q["short_48ms_qualified"]>=LIMITS["short_48ms_required"]
    assert a["source_hypotheses"]["global_bit_clock"] > a["source_hypotheses"]["reset_on_write"]
    assert a["source_hypotheses"]["global_bit_clock"] > a["source_hypotheses"]["frame_boundary_latch"]

@pytest.mark.parametrize("wrong",["reset_on_write","frame_boundary_latch"])
def test_synthetic_wrong_bit_clock_hypotheses_do_not_pass(wrong):
    f,pa=synth(wrong)
    a=score_f(f,pa)
    q=qualification(a,{"pa_duration_s":1.52})
    assert q["verdict"]!="global_bit_clock_persists_through_48ms_word_updates"
    assert a["source_hypotheses"][wrong]>a["source_hypotheses"]["global_bit_clock"]

def test_synthetic_stuck_at_pilot_fails():
    f,pa=synth(corrupt=True)
    q=qualification(score_f(f,pa),{"pa_duration_s":1.52})
    assert q["verdict"]!="global_bit_clock_persists_through_48ms_word_updates"

def test_phase_locked_48ms_not_free_phase_per_region():
    data=(ROOT/"tools/k6_tx16h_global_bitclock_analyze.py").read_text()
    assert "global_phase_heldout_adjustments=0" in data
    assert 'winner["code_phase_bits"]' in data
    assert "micro_30ms_not_in_acceptance=True" in data
    for unsafe in ("RtlCapture(","run_module(","open_port(",
                   "import serial","fd_write("):
        assert unsafe not in data

@pytest.mark.parametrize("run",("01","02"))
def test_real_TX16H_if_captured(run):
    p=Path.home()/(
        "flux-bench/tx-injection-20261122/tone-oscillator/"
        f"tx16h-bitclock-run{run}.npy")
    if not p.exists():pytest.skip("TX16H prospective RF capture not acquired")
    from k6_tx16h_global_bitclock_analyze import analyze_file
    a=analyze_file(p)
    assert a["raw_iq_sha256"]
    assert a["qualification"]["verdict"]=="global_bit_clock_persists_through_48ms_word_updates"
