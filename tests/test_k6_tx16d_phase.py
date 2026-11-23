"""TX16D independent subaudio phase memory, RF qualification frozen before capture.

Emulation is Cortex-M0 only. All synthetic tests are read-only.
"""
from pathlib import Path
import sys
import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests"),str(ROOT/"tools")]
from modem import k6mod
from test_k6_i2s import run,need_clang
from k6_tx16d_ctcss_phase_analyze import (
    FIRST_S,FS_PROC,OFF_S,INTRO_S,ON_S,END_S,
    NOMINAL_HZ,windows,evaluate_phase,
)

SOURCE=ROOT/"c/k6/mod/tx16d_ctcss_phase_gate.c"
START={0:0x4829,0x67:0x0080,0x07:0x61ce,0x51:0,
       0x52:0x0292,0x70:0,0x71:0}


def wrapper(tmp_path,rf=False,fixture=True,watchdog=True):
    p=tmp_path/f"tx16d-{rf}-{fixture}-{watchdog}.c"
    p.write_text(
        "#define TX16D_BENCH_ENABLE 1\n"
        f"#define TX16D_RF_ENABLE {int(rf)}\n"
        f"#define TX16D_FIXTURE_ACK {int(fixture)}\n"
        f"#define TX16D_WATCHDOG_ACK {int(watchdog)}\n"
        "#define TX16D_HZ 433500000u\n"
        f'#include "{SOURCE}"\n'
    )
    return p


@need_clang
@pytest.mark.parametrize("rf",[False,True])
def test_CTCSS_phase_module_write_gate_order_single_Tx_and_restore(tmp_path,rf):
    p=wrapper(tmp_path,rf=rf)
    code,entry=k6mod.build(str(p))
    assert entry==0 and 0<len(code)<4096
    tx={}
    ret,said,after,writes=run(
        dict(START),src=str(p),level=3,rx_hz=433500000,
        tx=tx,write_us=150,count=160_000_000)
    assert ret==9 and said[-1].startswith("tx16d n=9"),said
    assert [x[:2] for x in tx["log"] if x[0]=="tx_on"]==[("tx_on",1800)]
    assert tx["log"][-1][0]=="tx_off"
    assert [x[1] for x in tx["log"] if x[0]=="tx_pa"]==(
        [0,1,0] if rf else [0,0]
    )
    assert [v for reg,v,t in tx["w"] if reg==0x07]==[
        0x21cd,2064,0x61ce
    ]
    ct=[v for reg,v,t in tx["w"] if reg==0x51]
    assert ct==[0,0x9032]+[0,0x9032]*4+[0,0,0],ct
    assert all(reg not in (0x30,0x33,0x36,0x37,0x38,0x39,0x40,
                           0x08,0x70+3,0x5f)
               for reg,v,t in tx["w"])
    for reg in (0x07,0x51,0x52,0x70,0x71):
        assert after[reg]==START[reg]
    assert tx["log"][-1][2]<1_800_000


@need_clang
@pytest.mark.parametrize("fixture,watchdog",[(False,False),(False,True),(True,False)])
def test_RF_arming_rejects_missing_acknowledgment(tmp_path,fixture,watchdog):
    with pytest.raises(Exception):
        k6mod.build(str(wrapper(tmp_path,rf=True,fixture=fixture,watchdog=watchdog)))


@need_clang
def test_source_default_inert():
    tx={}
    ret,said,after,writes=run(dict(START),src=str(SOURCE),level=3,
                               rx_hz=433500000,tx=tx)
    assert ret==-9
    assert "disabled" in said[-1] and not tx.get("log")


@need_clang
@pytest.mark.parametrize("override,hz,ret_expected",[
    ({0:0x4819},433500000,-6),
    ({0x67:0x0130},433500000,-7),
    ({},144390000,-2),
    ({0x51:0x9032},433500000,-13),
])
def test_refuse_wrong_chip_occupied_channel_vfo_or_ctcss(tmp_path,override,hz,ret_expected):
    tx={};regs=dict(START);regs.update(override)
    ret,said,after,writes=run(regs,src=str(wrapper(tmp_path,rf=True)),
                              level=3,rx_hz=hz,tx=tx,write_us=150)
    assert ret==ret_expected,said
    if ret_expected==-13:
        assert tx["log"][-1][0]=="tx_off"
        assert after[0x51]==0x9032


def synth_audio(model,*,seed=774):
    onset=.812
    t=FIRST_S+np.arange(int(1.90*FS_PROC))/FS_PROC
    rng=np.random.default_rng(seed)
    f=400+2*(t-1)+rng.normal(0,6,len(t))
    effective_hz=NOMINAL_HZ-.053
    ons,offs=windows(onset)
    elapsed_off=0
    for k,(a,b) in enumerate(ons):
        if k: elapsed_off+=OFF_S[k-1]
        mask=(t>=a)&(t<b)
        if model=="free_running":
            phase=2*np.pi*effective_hz*(t[mask]-onset)+.73
        elif model=="frozen_during_off":
            phase=2*np.pi*effective_hz*(t[mask]-onset-elapsed_off)+.73
        elif model=="reset_on_enable":
            phase=2*np.pi*effective_hz*(t[mask]-a)+.73
        else:raise ValueError(model)
        f[mask]+=556*np.sin(phase)
    return f,t,onset


@pytest.mark.parametrize("model",[
    "free_running","frozen_during_off","reset_on_enable"
])
def test_synthetic_precommitted_model_trichotomy(model):
    f,t,start=synth_audio(model)
    x=evaluate_phase(f,t,start)
    assert x["frequency_and_phase_from_first_two_ON_only"]
    assert x["qualified_model_separation"],x
    assert x["selected_phase_model"]==model,x
    assert x["candidate_models"][model]["heldout_phase_rms_deg"]<5
    assert x["pilot_fitted_subaudio_hz"]==pytest.approx(NOMINAL_HZ-.053,abs=.08)


def test_heldout_cannot_leak_into_training_frequency_or_anchor():
    f,t,start=synth_audio("free_running")
    base=evaluate_phase(f,t,start)
    altered=f.copy()
    ons,offs=windows(start)
    for a,b in ons[2:]:
        mask=(t>=a)&(t<b)
        altered[mask]+=400*np.cos(2*np.pi*(NOMINAL_HZ-.053)*(t[mask]-start)+.7)
    scored=evaluate_phase(altered,t,start)
    assert scored["pilot_fitted_subaudio_hz"]==base["pilot_fitted_subaudio_hz"]
    assert scored["on_windows"][1]["global_phase_rad"]==base["on_windows"][1]["global_phase_rad"]
    assert scored["candidate_models"]["free_running"]["heldout_phase_rms_deg"]>base[
        "candidate_models"]["free_running"]["heldout_phase_rms_deg"]


def test_probe_waveform_does_not_alias_off_and_on_periods():
    on,off=windows(.8)
    assert len(on)==len(off)==5
    assert on[-1][1]-on[0][0]<1.5
    assert 0.12<=off[-1][1]-off[-1][0]<.13
    assert INTRO_S != ON_S
    assert len(set(OFF_S))==4
    assert all(abs((n*100)%1)>.05 for n in OFF_S)
    assert all(x[0]<x[1] for x in on+off)


def test_scorer_read_only_no_hardware_controls():
    s=(ROOT/"tools/k6_tx16d_ctcss_phase_analyze.py").read_text()
    for pattern in ("RtlCapture(","run_module(","open_port(",
                    "mutate_library(","import serial","tx_on("):
        assert pattern not in s
    assert "holdout_ON_indexes=[2,3,4]" in s


@pytest.mark.parametrize("run",("01","02"))
def test_physical_capture_if_exists(run):
    path=Path.home()/(
        "flux-bench/tx-injection-20261122/tone-oscillator/"
        f"tx16d-phase-run{run}.npy"
    )
    if not path.exists():pytest.skip("TX16D conducted capture not yet acquired")
    from k6_tx16d_ctcss_phase_analyze import analyze_file
    scored=analyze_file(path)
    assert scored["raw_iq_sha256"]
    assert scored["gate_phase"]["on_off_ratio"]>8
    # The two physical runs disqualified the three frozen phase models.
    # This is a regression that preserves the negative/inconclusive
    # result; it must not silently promote the nearest model to success.
    assert not scored["gate_phase"]["qualified_model_separation"]
    assert scored["gate_phase"]["selected_phase_model"]=="undetermined"
    other=Path.home()/(
        "flux-bench/tx-injection-20261122/tone-oscillator/"
        "tx16d-phase-run01-phase-v1.json")
    if other.exists():
        import json
        reference=json.loads(other.read_text())["gate_phase"]
        for model in ("free_running","frozen_during_off","reset_on_enable"):
            assert abs(reference["candidate_models"][model]["heldout_phase_rms_deg"]-
                       scored["gate_phase"]["candidate_models"][model]["heldout_phase_rms_deg"])<.15
