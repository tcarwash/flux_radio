"""TX16E B-chip DCS code/polarity module and RF Golay-stream scorer.

Cortex-M0 emulator does not transmit. Synthetic discriminator tests
fix time, ordering and polarity before any physical recording.
"""
from pathlib import Path
import sys
import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests"),str(ROOT/"tools")]
from modem import k6mod
from test_k6_i2s import run,need_clang
from k6_tx16e_dcs_rf_analyze import (
    BAUD,CODES,EXPECT,FIRST_S,FS_PROC,INTRO_OFF_S,HOLD_S,TAIL_OFF_S,
    golay23,bits,layout,score_f,qualify,LIMITS,
)

SOURCE=ROOT/"c/k6/mod/tx16e_dcs_codeword.c"
START={0:0x4829,0x67:0x0080,0x07:0x61ce,0x51:0,
       0x52:0x0292,0x70:0,0x71:0,0x08:0x8000}


def wrapper(tmp_path,rf=False,fixture=True,watchdog=True):
    p=tmp_path/f"tx16e-{rf}-{fixture}-{watchdog}.c"
    p.write_text(
        "#define TX16E_BENCH_ENABLE 1\n"
        f"#define TX16E_RF_ENABLE {int(rf)}\n"
        f"#define TX16E_FIXTURE_ACK {int(fixture)}\n"
        f"#define TX16E_WATCHDOG_ACK {int(watchdog)}\n"
        "#define TX16E_HZ 433500000u\n"
        f'#include "{SOURCE}"\n'
    )
    return p


@need_clang
@pytest.mark.parametrize("rf",[False,True])
def test_real_C_DCS_reg08_stream_and_polarity_exact_single_Tx(tmp_path,rf):
    p=wrapper(tmp_path,rf=rf)
    code,entry=k6mod.build(str(p))
    assert entry==0 and len(code)<4096
    tx={}
    ret,said,after,writes=run(
        dict(START),src=str(p),level=3,rx_hz=433500000,
        tx=tx,write_us=150,count=150_000_000)
    assert ret==4 and said[-1].startswith("tx16e 4 DCS"),said
    assert tx["log"][0][:2]==("tx_on",1800)
    assert tx["log"][-1][0]=="tx_off"
    assert [z[1] for z in tx["log"] if z[0]=="tx_pa"]==(
        [0,1,0] if rf else [0,0]
    )
    dcs=[v for reg,v,t in tx["w"] if reg==0x08]
    assert dcs==[0x0813,0x8763,0x0815,0x86b7,
                 0x0813,0x8763,0x0815,0x86b7]
    mode=[v for reg,v,t in tx["w"] if reg==0x51]
    assert mode==[0,0x8032,0x8032,0xa032,0xa032,0,0,0],mode
    assert [v for reg,v,t in tx["w"] if reg==0x07]==[0x0ad7,0x61ce]
    assert all(reg not in (0x30,0x33,0x36,0x37,0x38,0x39,0x40,
                           0x5f) for reg,v,t in tx["w"])
    for reg in (0x07,0x51,0x52,0x70,0x71):
        assert after[reg]==START[reg]
    assert tx["log"][-1][2]<1_800_000


@need_clang
@pytest.mark.parametrize("fixture,watchdog",[(False,False),(False,True),(True,False)])
def test_RF_acknowledgments_required(tmp_path,fixture,watchdog):
    with pytest.raises(Exception):
        k6mod.build(str(wrapper(tmp_path,rf=True,fixture=fixture,watchdog=watchdog)))


@need_clang
def test_inert_default():
    tx={}
    ret,said,after,writes=run(dict(START),src=str(SOURCE),level=3,
                               rx_hz=433500000,tx=tx)
    assert ret==-9 and not tx.get("log")
    assert "disabled" in said[-1]


@need_clang
@pytest.mark.parametrize("override,hz,result",[
    ({0:0x4819},433500000,-6),
    ({0x67:0x0140},433500000,-7),
    ({},144390000,-2),
    ({0x51:0x8032},433500000,-13),
])
def test_source_rejects_unsafe_chip_channel_or_foreign_DCS(tmp_path,override,hz,result):
    tx={};regs=dict(START);regs.update(override)
    ret,said,after,writes=run(regs,src=str(wrapper(tmp_path,rf=True)),
                              level=3,rx_hz=hz,tx=tx,write_us=150)
    assert ret==result,said
    if result==-13:
        assert tx["log"][-1][0]=="tx_off"
        assert after[0x51]==0x8032


def test_dcs_codeword_matches_Rust_b_driver_Golay():
    assert golay23(0o023)==0x763813
    assert golay23(0o025)==0x6b7815
    assert [(x&0xfff,0x8000|((x>>12)&0xfff))
            for x in (golay23(0o023),golay23(0o025))]==[
               (0x813,0x8763),(0x815,0x86b7)]
    assert len(bits(0o023,"lsb"))==23
    assert not np.array_equal(bits(0o023,"lsb"),bits(0o025,"lsb"))


def synth_dcs(*,amplitude=600,orientation="lsb",sign=1,
              switch_codes=True,seed=81):
    onset=.802
    fs=FS_PROC
    t=FIRST_S+np.arange(int(round(1.9*fs)))/fs
    rng=np.random.default_rng(seed)
    f=420+2*(t-1.5)+rng.normal(0,30,len(t))
    start,states,end=layout(onset)
    amp=np.full(len(t),.10)
    amp[(t>=onset)&(t<end[1])]=5.
    for k,(a,b) in enumerate(states):
        ix,inv=EXPECT[k]
        if not switch_codes:ix=0
        mask=(t>=a)&(t<b)
        tm=t[mask]
        # Independent serial sequencer restart phase per state, which
        # the decoder is allowed to optimize, NOT arbitrary bit coding.
        phase_offsets=[2.4,6.7,13.2,19.6]
        bit_ix=np.floor((tm*BAUD+phase_offsets[k])%23).astype(int)
        codebits=bits(CODES[ix],orientation)[bit_ix]
        f[mask]+=amplitude*sign*(-1 if inv else 1)*codebits
    return f,onset


@pytest.mark.parametrize("orientation,sign",[
    ("lsb",1),("lsb",-1),("msb",1),("msb",-1)
])
def test_synthetic_DCS_decoder_recovers_code_switch_and_polarity(orientation,sign):
    f,onset=synth_dcs(orientation=orientation,sign=sign)
    score=score_f(f,onset)
    verdict=qualify(score,{"pa_duration_s":1.52})
    assert score["pilot_learned_source_convention"]["order"]==orientation,score
    assert score["pilot_learned_source_convention"]["sign"]==sign,score
    assert verdict["verdict"]=="dcs_codeword_and_polarity_updates_verified",verdict
    assert verdict["heldout_codeword_and_polarity_correct"]==3


def test_synthetic_fixed_code_cannot_pass_as_code_switch():
    f,onset=synth_dcs(switch_codes=False)
    s=score_f(f,onset)
    q=qualify(s,{"pa_duration_s":1.52})
    assert q["verdict"]!="dcs_codeword_and_polarity_updates_verified"


def test_synthetic_receiver_noise_cannot_pass_generator_evidence():
    rng=np.random.default_rng(910)
    f=rng.normal(0,27,int(1.9*FS_PROC))
    s=score_f(f,.802)
    q=qualify(s,{"pa_duration_s":1.52})
    assert q["verdict"]!="dcs_codeword_and_polarity_updates_verified"
    assert not q["dcs_source_RF_energy_present"]


def test_scorer_has_no_radio_or_SDR_device_access():
    text=(ROOT/"tools/k6_tx16e_dcs_rf_analyze.py").read_text()
    for unsafe in ("RtlCapture(","run_module(","open_port(",
                   "mutate_library(","import serial","fd_write("):
        assert unsafe not in text
    assert LIMITS["required_heldout_correct"]==3
    assert len(EXPECT)==4


def test_first_physical_capture_aborted_before_PA_without_carrier():
    # First attempted TX16E used a non-scalar readback assumption and
    # correctly failed before PA, returning -14. Preserve that negative.
    p=Path.home()/(
        "flux-bench/tx-injection-20261122/tone-oscillator/"
        "tx16e-dcs-run01.npy")
    if not p.exists(): pytest.skip("first TX16E probe has not run")
    from k6_tx_tone_rf_analyze import demod_raw
    from k6_tx16a_subaudio_rf_analyze import detect_pa_rise
    import json
    fm,mag=demod_raw(p,early_s=FIRST_S,late_s=2.55)
    with pytest.raises(ValueError,match="no resolved conducted RF carrier"):
        detect_pa_rise(mag)
    hw=json.loads(p.with_suffix(".json").read_text())["hardware_lab_transaction"]
    assert hw["module_completion"]["result"]==-14
    assert not hw["transmission_confirmed_by_firmware"]
    assert hw["original_module_restored"] and hw["original_radio_frequency_restored"]


@pytest.mark.parametrize("run",("01","02"))
def test_optional_revised_DCS_RF_capture(run):
    path=Path.home()/(
        "flux-bench/tx-injection-20261122/tone-oscillator/"
        f"tx16e-dcs-v2-run{run}.npy"
    )
    if not path.exists(): pytest.skip("revised TX16E RF trial not yet present")
    from k6_tx16e_dcs_rf_analyze import analyze_file
    r=analyze_file(path)
    assert r["source_rf_iq_sha256"]
    assert r["qualification"]["dcs_source_RF_energy_present"]
    assert r["qualification"]["verdict"]=="dcs_codeword_and_polarity_updates_verified"
    assert r["qualification"]["heldout_codeword_and_polarity_correct"]==3
    assert r["bitstream"]["pilot_learned_source_convention"]["order"]=="lsb"
    assert r["bitstream"]["pilot_learned_source_convention"]["sign"]==-1
    assert all(state["best_code_and_polarity_correct"]
               for state in r["bitstream"]["states"])
