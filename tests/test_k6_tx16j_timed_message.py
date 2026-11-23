"""TX16J first chosen 40bit raw-DCS FM payload on K6 B-chip.

Test exactly the 40-bit known chosen string RADIO (hex 524144494f),
not a correlation optimized 23-bit codeword ID. Source labels and
separate four 1/0 controls are frozen before actual RF.
"""
from pathlib import Path
import sys

import numpy as np
import pytest
from scipy.signal import butter,sosfiltfilt

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests"),str(ROOT/"tools")]
from modem import k6mod
from test_k6_i2s import run,need_clang
from k6_tx16j_timed_message_analyze import (
    FIRST_S,FS_PROC,PAYLOAD_BITS,MESSAGE,BAUD,BIT_S,CTRL_S,
    PILOT_WORD,windows,score_f,qualify,LIMITS,
)
from k6_tx16f_raw_dcs_rf_analyze import bits

SOURCE=ROOT/"c/k6/mod/tx16j_timed_message.c"
INIT={0:0x4829,0x67:0x0080,0x07:0x61ce,0x08:0,0x51:0,
      0x52:0x0292,0x70:0,0x71:0}

def wrapper(tmp_path,rf=False,load=True,wd=True):
    p=tmp_path/f"tx16j-{rf}-{load}-{wd}.c"
    p.write_text("#define K6_MODULE_LEVEL 3\n"
                 "#define TX16J_BENCH_ENABLE 1\n"
                 f"#define TX16J_RF_ENABLE {int(rf)}\n"
                 f"#define TX16J_FIXTURE_ACK {int(load)}\n"
                 f"#define TX16J_WATCHDOG_ACK {int(wd)}\n"
                 "#define TX16J_HZ 433500000u\n"
                 f'#include "{SOURCE}"\n')
    return p

@need_clang
@pytest.mark.parametrize("rf",[False,True])
def test_transmit_40_chosen_bits_under_one_tx_and_restore(tmp_path,rf):
    p=wrapper(tmp_path,rf=rf)
    code,entry=k6mod.build(str(p))
    assert 0<len(code)<4096 and entry==0
    tx={}
    ret,said,after,writes=run(dict(INIT),src=str(p),level=3,
                               rx_hz=433500000,tx=tx,
                               write_us=150,count=150_000_000)
    assert ret==40,said
    assert said[-1]=="tx16j RADIO 40bit NRZ module complete"
    assert tx["log"][0][:2]==("tx_on",1800)
    assert tx["log"][-1][0]=="tx_off"
    assert [x[1] for x in tx["log"] if x[0]=="tx_pa"]==(
        [0,1,0] if rf else [0,0])
    assert [v for reg,v,t in tx["w"] if reg==8]==(
        [0x0813,0x8763]+
        [v for bit in (1,0,1,0) for v in
         ((0xfff,0x87ff) if bit else (0,0x8000))]+
        [v for bit in PAYLOAD_BITS for v in
         ((0xfff,0x87ff) if bit else (0,0x8000))]
    )
    assert [v for reg,v,t in tx["w"] if reg==0x07]==[0xad7]
    assert all(reg not in (0x30,0x33,0x36,0x37,0x38,0x39,0x40,0x5f)
               for reg,v,t in tx["w"])
    assert [v for reg,v,t in tx["w"] if reg==0x51]==[
        0]+[0x8032]*(1+4+40)+[0,0,0]
    assert tx["log"][-1][2]<1_800_000
    for reg in (0x51,0x52,0x70,0x71):assert after[reg]==INIT[reg]

@need_clang
@pytest.mark.parametrize("load,wd",[(False,True),(True,False),(False,False)])
def test_Bench_requires_all_RF_acknowledgments(tmp_path,load,wd):
    with pytest.raises(Exception):
        k6mod.build(str(wrapper(tmp_path,rf=True,load=load,wd=wd)))

@need_clang
def test_default_inert_and_non_keyed():
    tx={}
    ret,said,after,writes=run(dict(INIT),src=str(SOURCE),
                               level=3,rx_hz=433500000,tx=tx)
    assert ret==-9 and not tx.get("log")

@need_clang
@pytest.mark.parametrize("override,hz,ret_want",[
    ({0:0x4819},433500000,-6),
    ({0x67:0x0140},433500000,-7),
    ({},144390000,-2),
    ({0x51:0x8032},433500000,-13),
])
def test_unsafe_radio_state_refused(tmp_path,override,hz,ret_want):
    regs=dict(INIT);regs.update(override);tx={}
    ret,said,after,writes=run(regs,src=str(wrapper(tmp_path,rf=True)),
                              level=3,rx_hz=hz,tx=tx,write_us=150)
    assert ret==ret_want,said
    if ret_want==-13:assert tx["log"][-1][0]=="tx_off"

def synth(*,same_message=True,control_source=True,seed=900):
    rng=np.random.default_rng(seed)
    pa=.812
    t=FIRST_S+np.arange(int(1.95*FS_PROC))/FS_PROC
    yy=np.full(len(t),380.,dtype=float)
    pilot,controls,payload,end=windows(pa)
    m=(t>=pilot[0])&(t<pilot[1])
    ii=np.floor((t[m]*BAUD+11.5)%23).astype(int)
    yy[m]+=-540*bits(PILOT_WORD,"lsb")[ii]
    if control_source:
        for a,b,bit in controls:
            m=(t>=a)&(t<b)
            yy[m]+= -500 if bit else 500
        for a,b,bit in payload:
            m=(t>=a)&(t<b)
            coded_bit=bit if same_message else 0
            yy[m]+= -500 if coded_bit else 500
    # Model moderate analog low-pass and RF discriminator noise
    z=sosfiltfilt(butter(2,170.,btype="lowpass",
                         fs=FS_PROC,output="sos"),yy)
    return z+rng.normal(0,24,len(z)),pa

def test_message_bits_are_predeclared_literal_ASCII():
    assert MESSAGE==b"RADIO"
    assert MESSAGE.hex()=="524144494f"
    assert len(PAYLOAD_BITS)==40
    assert PAYLOAD_BITS==tuple((b>>i)&1 for b in MESSAGE for i in reversed(range(8)))
    p,ctrl,msg,end=windows(.81)
    assert len(ctrl)==4 and len(msg)==40
    assert end[1]-.81<1.58
    assert BIT_S==.020 and CTRL_S==.095

def test_synthetic_exact_40bit_message_RF_decodes():
    yy,pa=synth()
    s=score_f(yy,pa)
    q=qualify(s,{"pa_duration_s":1.48})
    assert q["verdict"]=="exact_40bit_FLUX_message_recovered_from_raw_DCS_NRB",q
    assert s["decoded_message_hex"]=="524144494f"
    assert s["payload_bit_errors"]==0
    assert s["FM_control_separation_hz"]>600

def test_repeating_constant_zero_message_does_not_falsely_pass():
    yy,pa=synth(same_message=False)
    s=score_f(yy,pa);q=qualify(s,{"pa_duration_s":1.48})
    assert q["verdict"]!="exact_40bit_FLUX_message_recovered_from_raw_DCS_NRB"
    assert s["payload_bit_errors"]>10

def test_disabled_radio_binary_source_cannot_pass():
    yy,pa=synth(control_source=False)
    s=score_f(yy,pa);q=qualify(s,{"pa_duration_s":1.48})
    assert q["verdict"]!="exact_40bit_FLUX_message_recovered_from_raw_DCS_NRB"

def test_decoder_read_only_and_no_payload_training():
    s=(ROOT/"tools/k6_tx16j_timed_message_analyze.py").read_text()
    for bad in ("RtlCapture(","open_port(","import serial","fd_write(","run_module("):
        assert bad not in s
    assert "pilot_only_and_control_only_training=True" in s
    assert LIMITS["max_payload_bit_errors_for_exact_message"]==0

@pytest.mark.parametrize("run",("01","02"))
def test_actual_rf_if_captured(run):
    p=Path.home()/(
        "flux-bench/tx-injection-20261122/tone-oscillator/"
        f"tx16j-radio40-run{run}.npy"
    )
    if not p.exists():pytest.skip("prospective TX16J message RF not captured")
    from k6_tx16j_timed_message_analyze import analyze_file
    a=analyze_file(p)
    assert a["iq_sha256"]
    assert a["rf"]["pa_duration_s"]>=1.46
    assert a["message_decode"]["decoded_message_hex"]=="524144494f"
    assert a["message_decode"]["payload_bit_errors"]==0
    assert a["message_decode"]["decoded_bytes_exact"]
    assert a["qualification"]["exact_message_recovered"]
    assert a["qualification"]["payload_bits_correct"]==40
