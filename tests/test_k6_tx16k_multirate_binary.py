"""TX16K prospective 3 payload-rate independent binary FM source test.

Exact HELLO/RADIO/FLUX! 40bit messages; 100/142.9/200bps.
Cortex-M0 safety + source schedule and independent synthetic SDR decoder.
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
from k6_tx16f_raw_dcs_rf_analyze import bits
from k6_tx16k_multirate_binary_analyze import (
    MESSAGES,BIT_S,CTRL_BITS,FIRST_S,FS_PROC,BAUD,DCS_PILOT,
    layout,source_bits,score_f,qualify,LIMITS,
)
SOURCE=ROOT/"c/k6/mod/tx16k_multirate_binary.c"
INIT={0:0x4829,0x67:0x0080,0x07:0x61ce,0x08:0,0x51:0,
      0x52:0x0292,0x70:0,0x71:0}

def wrapper(tmp_path,rf=False,fixture=True,watchdog=True):
    p=tmp_path/f"tx16k-{rf}-{fixture}-{watchdog}.c"
    p.write_text("#define K6_MODULE_LEVEL 3\n"
                 "#define TX16K_BENCH_ENABLE 1\n"
                 f"#define TX16K_RF_ENABLE {int(rf)}\n"
                 f"#define TX16K_FIXTURE_ACK {int(fixture)}\n"
                 f"#define TX16K_WATCHDOG_ACK {int(watchdog)}\n"
                 "#define TX16K_HZ 433500000u\n"
                 f'#include "{SOURCE}"\n')
    return p

@need_clang
@pytest.mark.parametrize("rf",[False,True])
def test_three_messages_exact_register_sequence_under_one_lease(tmp_path,rf):
    source=wrapper(tmp_path,rf=rf)
    code,entry=k6mod.build(str(source))
    assert entry==0 and 0<len(code)<4096
    tx={}
    ret,said,after,writes=run(dict(INIT),src=str(source),level=3,
                               rx_hz=433500000,tx=tx,
                               write_us=150,count=180_000_000)
    assert ret==120,said
    assert said[-1]=="tx16k 120binary bits 3rates complete"
    assert tx["log"][0][:2]==("tx_on",1800)
    assert tx["log"][-1][0]=="tx_off"
    assert [a[1] for a in tx["log"] if a[0]=="tx_pa"]==(
        [0,1,0] if rf else [0,0])
    data=[v for reg,v,t in tx["w"] if reg==8]
    assert data[:2]==[0x0813,0x8763]
    wanted=[v for bit in CTRL_BITS for v in (
        (0xfff,0x87ff) if bit else (0,0x8000)
    )]
    wanted.extend(v for msg in MESSAGES for bit in source_bits(msg)
                  for v in ((0xfff,0x87ff) if bit else (0,0x8000)))
    assert data[2:]==wanted
    assert len(data)==2+(4+120)*2
    assert [v for reg,v,t in tx["w"] if reg==0x51]==[
        0]+[0x8032]*(1+4+120)+[0,0,0]
    assert [v for reg,v,t in tx["w"] if reg==0x07]==[0x0ad7]
    assert all(reg not in (0x30,0x33,0x36,0x37,0x38,0x39,0x40,0x5f)
               for reg,v,t in tx["w"])
    assert tx["log"][-1][2]<1_800_000
    for reg in (0x51,0x52,0x70,0x71):
        assert after[reg]==INIT[reg]

@need_clang
@pytest.mark.parametrize("fixture,wd",[(False,True),(True,False),(False,False)])
def test_RF_arming_requires_all_acks(tmp_path,fixture,wd):
    with pytest.raises(Exception):
        k6mod.build(str(wrapper(tmp_path,rf=True,
                                fixture=fixture,watchdog=wd)))

@need_clang
def test_default_source_inert_no_TX():
    tx={}
    ret,said,after,writes=run(dict(INIT),src=str(SOURCE),
                               level=3,rx_hz=433500000,tx=tx)
    assert ret==-9 and not tx.get("log")

@need_clang
@pytest.mark.parametrize("change,hz,want",[
    ({0:0x4819},433500000,-6),
    ({0x67:0x0140},433500000,-7),
    ({},144390000,-2),
    ({0x51:0x8032},433500000,-13),
])
def test_refuse_unsafe_state(tmp_path,change,hz,want):
    registers=dict(INIT);registers.update(change);tx={}
    ret,said,after,writes=run(registers,src=str(wrapper(tmp_path,rf=True)),
                              level=3,rx_hz=hz,tx=tx,write_us=150)
    assert ret==want,said
    if want==-13:assert tx["log"][-1][0]=="tx_off"

def synthetic(*,corrupt_tier=-1,noise=30,seed=991):
    rng=np.random.default_rng(seed)
    pa=.817
    t=FIRST_S+np.arange(int(1.95*FS_PROC))/FS_PROC
    f=np.full(len(t),375.,dtype=float)
    pilot,controls,messages,end=layout(pa)
    m=(t>=pilot[0])&(t<pilot[1])
    idx=np.floor((t[m]*BAUD+11.6)%23).astype(int)
    f[m]+=-570*bits(DCS_PILOT,"lsb")[idx]
    for a,b,bit in controls:
        m=(t>=a)&(t<b)
        f[m]+=-540 if bit else 540
    for tier,msg in enumerate(messages):
        for a,b,bit in msg:
            m=(t>=a)&(t<b)
            transmitted=0 if tier==corrupt_tier else bit
            f[m]+=-540 if transmitted else 540
    out=sosfiltfilt(butter(2,300.,fs=FS_PROC,btype="lowpass",
                          output="sos"),f)
    out+=rng.normal(0,noise,len(out))
    return out,pa

def test_source_message_bits_and_total_RF_lease():
    assert MESSAGES==(b"HELLO",b"RADIO",b"FLUX!")
    assert tuple(round(1/d,3) for d in BIT_S)==(100.0,142.857,200.0)
    assert all(len(source_bits(msg))==40 for msg in MESSAGES)
    _,controls,regions,end=layout(.817)
    assert len(controls)==4 and len(regions)==3
    assert all(len(s)==40 for s in regions)
    assert 1.45<end[1]-.817<1.57
    assert all(len(set(regions[i][j][2] for j in range(40)))==2
               for i in range(3))

def test_synthetic_all_rates_decode_zero_error():
    f,pa=synthetic()
    r=score_f(f,pa)
    q=qualify(r,{"pa_duration_s":1.52})
    assert all(d["bit_errors"]==0 for d in r["messages"]),r
    assert all(x["zero_error_qualified"] for x in
               q["three_rates_independent_verdicts"]),q
    assert q["highest_zero_error_message_rate_bps"]==200
    assert r["pilot_and_controls_only_training"]

@pytest.mark.parametrize("bad_tier",[0,1,2])
def test_synthetic_stuck_zero_one_tier_cannot_pass_that_tier(bad_tier):
    f,pa=synthetic(corrupt_tier=bad_tier)
    s=score_f(f,pa)
    q=qualify(s,{"pa_duration_s":1.52})
    assert s["messages"][bad_tier]["bit_errors"]>=10
    assert not q["three_rates_independent_verdicts"][bad_tier]["zero_error_qualified"]

def test_scorer_read_only_and_fixed_receivers():
    txt=(ROOT/"tools/k6_tx16k_multirate_binary_analyze.py").read_text()
    assert "payload_source_clock_rate_never_fitted_from_payload=True" in txt
    assert LIMITS["max_message_bit_errors_for_qualification"]==0
    for needle in ("RtlCapture(","run_module(","open_port(","import serial",
                   "fd_write("):
        assert needle not in txt

@pytest.mark.parametrize("run",("01","02"))
def test_real_multirate_RF_when_available(run):
    p=Path.home()/(
        "flux-bench/tx-injection-20261122/tone-oscillator/"
        f"tx16k-multirate-run{run}.npy")
    if not p.exists():pytest.skip("TX16K physical capture not yet acquired")
    from k6_tx16k_multirate_binary_analyze import analyze_file
    s=analyze_file(p)
    import hashlib,json
    assert s["source_iq_sha256"]==hashlib.sha256(p.read_bytes()).hexdigest()
    assert s["RF"]["pa_duration_s"]>=1.45
    assert s["qualification"]["highest_zero_error_message_rate_bps"]==200
    assert [(m["intended_ascii"],m["bit_errors"],m["decoded_exact"])
            for m in s["decode"]["messages"]]==[
                ("HELLO",0,True),("RADIO",0,True),("FLUX!",0,True)]
    assert all(x["zero_error_qualified"] for x in
               s["qualification"]["three_rates_independent_verdicts"])
    receipt=json.loads(p.with_suffix(".json").read_text())["hardware_lab_transaction"]
    assert receipt["module_completion"]["result"]==120
    assert receipt["transmission_confirmed_by_firmware"]
    assert receipt["original_module_restored"]
    assert receipt["original_radio_frequency_restored"]
