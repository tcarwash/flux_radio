"""TX16F: actual non-Golay 23-bit register words, Cortex-M0 and synthetic RF.

The two custom 23-bit words are NOT valid Golay(23,12) DCS codewords.
This tests an independent raw digital input to the B-chip's subaudio
serial transmitter, not direct arbitrary complex RF I/Q.
"""
from pathlib import Path
import sys
import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests"),str(ROOT/"tools")]
from modem import k6mod
from test_k6_i2s import run,need_clang
from k6_tx16f_raw_dcs_rf_analyze import (
    BAUD,WORDS,EXPECT,FIRST_S,FS_PROC,golay23,bits,layout,score_f,qualify,LIMITS,
)

SOURCE=ROOT/"c/k6/mod/tx16f_raw_dcs23.c"
INIT={0:0x4829,0x67:0x0080,0x07:0,0x51:0,
      0x52:0x0292,0x70:0,0x71:0,0x08:0}


def wrapper(tmp_path,rf=False,fixture=True,watchdog=True):
    p=tmp_path/f"tx16f-{rf}-{fixture}-{watchdog}.c"
    p.write_text(
        "#define K6_MODULE_LEVEL 3\n"
        "#define TX16F_BENCH_ENABLE 1\n"
        f"#define TX16F_RF_ENABLE {int(rf)}\n"
        f"#define TX16F_FIXTURE_ACK {int(fixture)}\n"
        f"#define TX16F_WATCHDOG_ACK {int(watchdog)}\n"
        "#define TX16F_HZ 433500000u\n"
        f'#include "{SOURCE}"\n'
    )
    return p


@need_clang
@pytest.mark.parametrize("rf",[False,True])
def test_raw_23bit_words_loaded_under_one_TX_with_exact_polarity(tmp_path,rf):
    source=wrapper(tmp_path,rf=rf)
    code,entry=k6mod.build(str(source))
    assert entry==0 and len(code)<4096
    tx={}
    ret,said,after,writes=run(dict(INIT),src=str(source),
                               level=3,rx_hz=433500000,tx=tx,
                               write_us=150,count=150_000_000)
    assert ret==4,said
    assert said[-1].startswith("tx16f raw 23-bit n=4")
    assert tx["log"][0][:2]==("tx_on",1800)
    assert tx["log"][-1][0]=="tx_off"
    assert [x[1] for x in tx["log"] if x[0]=="tx_pa"]==(
        [0,1,0] if rf else [0,0])
    assert [v for reg,v,t in tx["w"] if reg==0x08]==[
        0x0813,0x8763,0x0a77,0x82ea,
        0x0a48,0x80f4,0x0a77,0x82ea]
    assert [v for reg,v,t in tx["w"] if reg==0x51]==[
        0,0x8032,0x8032,0x8032,0xa032,0,0,0]
    assert [v for reg,v,t in tx["w"] if reg==0x07]==[0x0ad7]
    assert after[0x07]==0x0ad7  # simulated core RX init not invoked
    for reg in (0x51,0x52,0x70,0x71):assert after[reg]==INIT[reg]
    assert all(reg not in (0x30,0x33,0x36,0x37,0x38,0x39,0x40,0x5f)
               for reg,val,t in tx["w"])
    assert tx["log"][-1][2]<1_800_000


@need_clang
@pytest.mark.parametrize("fixture,watchdog",[(False,False),(True,False),(False,True)])
def test_RF_requires_independent_dummy_load_and_watchdog_ack(tmp_path,fixture,watchdog):
    with pytest.raises(Exception):
        k6mod.build(str(wrapper(tmp_path,rf=True,fixture=fixture,
                                watchdog=watchdog)))


@need_clang
def test_inert_default_source():
    tx={}
    ret,said,after,writes=run(dict(INIT),src=str(SOURCE),level=3,
                               rx_hz=433500000,tx=tx)
    assert ret==-9 and not tx.get("log")


@need_clang
@pytest.mark.parametrize("over,hz,code",[
    ({0:0x4819},433500000,-6),
    ({0x67:0x0140},433500000,-7),
    ({},144390000,-2),
    ({0x51:0x8032},433500000,-13),
])
def test_module_rejects_wrong_chip_occupied_channel_or_foreign_DCS(tmp_path,over,hz,code):
    tx={};reg=dict(INIT);reg.update(over)
    ret,said,after,writes=run(reg,src=str(wrapper(tmp_path,rf=True)),
                              level=3,rx_hz=hz,tx=tx,write_us=150)
    assert ret==code,said
    if code==-13:
        assert tx["log"][-1][0]=="tx_off"
        assert after[0x51]==0x8032


def max_cyclic_abs_correlation(w1,w2):
    a=bits(w1,"lsb")
    b=bits(w2,"lsb")
    aa=(a-np.mean(a))/np.std(a)
    bb=(b-np.mean(b))/np.std(b)
    return max(abs(float(np.dot(aa,np.roll(bb,k))/len(aa)))
               for k in range(23))


def test_custom_words_are_actually_not_valid_Golay_and_well_separated():
    assert WORDS==(0x763813,0x2eaa77,0x0f4a48)
    assert WORDS[0]==golay23(0o23)
    valid={golay23(k) for k in range(0x800)}
    assert WORDS[1] not in valid and WORDS[2] not in valid
    assert all(w & 0x800 for w in WORDS)  # preserve framing bit
    assert 0 < max(WORDS) < 1<<23
    assert max_cyclic_abs_correlation(WORDS[0],WORDS[1])<.31
    assert max_cyclic_abs_correlation(WORDS[0],WORDS[2])<.31
    assert max_cyclic_abs_correlation(WORDS[1],WORDS[2])<.30


def synth_raw(*,orientation="lsb",sign=-1,rewrite=True,seed=115):
    onset=.809
    t=FIRST_S+np.arange(int(1.9*FS_PROC))/FS_PROC
    rng=np.random.default_rng(seed)
    f=290+rng.normal(0,35,len(t))
    before,states,after=layout(onset)
    for i,(start,stop) in enumerate(states):
        idx,inverted=EXPECT[i]
        if not rewrite:idx=0
        mask=(t>=start)&(t<stop)
        ti=t[mask]
        bitpos=np.floor((ti*BAUD+[4.9,12.8,19.7,8.5][i])%23).astype(int)
        f[mask]+=580*sign*(-1 if inverted else 1)*bits(WORDS[idx],orientation)[bitpos]
    return f,onset


@pytest.mark.parametrize("orientation,sign",[
    ("lsb",-1),("lsb",1),("msb",-1),("msb",1)
])
def test_synthetic_non_Golay_serializer_and_polarity(orientation,sign):
    f,onset=synth_raw(orientation=orientation,sign=sign)
    r=score_f(f,onset)
    q=qualify(r,{"pa_duration_s":1.52})
    assert r["pilot_learned_source_convention"]["order"]==orientation
    assert r["pilot_learned_source_convention"]["sign"]==sign
    assert q["verdict"]=="raw_non_golay_dcs23_and_polarity_verified",q
    assert q["heldout_codeword_and_polarity_correct"]==3


def test_synthetic_standard_code_repeated_must_not_look_like_raw_words():
    f,onset=synth_raw(rewrite=False)
    q=qualify(score_f(f,onset),{"pa_duration_s":1.52})
    assert q["verdict"]!="raw_non_golay_dcs23_and_polarity_verified"


def test_synthetic_noise_must_not_qualify():
    rng=np.random.default_rng(913)
    f=rng.normal(0,27,int(1.90*FS_PROC))
    q=qualify(score_f(f,.809),{"pa_duration_s":1.52})
    assert q["verdict"]!="raw_non_golay_dcs23_and_polarity_verified"


def test_analyzer_read_only_and_predeclared_bit_order():
    src=(ROOT/"tools/k6_tx16f_raw_dcs_rf_analyze.py").read_text()
    assert "pilot" in src.lower() and "winner" in src
    for forbidden in ("RtlCapture(","run_module(","open_port(",
                      "mutate_library(","import serial","fd_write("):
        assert forbidden not in src
    assert LIMITS["required_heldout_correct"]==3


@pytest.mark.parametrize("run",("01","02"))
def test_if_physical_RAW23_RF_IQ_exists(run):
    p=Path.home()/(
        "flux-bench/tx-injection-20261122/tone-oscillator/"
        f"tx16f-raw23-run{run}.npy"
    )
    if not p.exists():pytest.skip("TX16F RF not yet captured")
    from k6_tx16f_raw_dcs_rf_analyze import analyze_file
    r=analyze_file(p)
    assert r["source_rf_iq_sha256"]
    assert r["qualification"]["verdict"]=="raw_non_golay_dcs23_and_polarity_verified"
