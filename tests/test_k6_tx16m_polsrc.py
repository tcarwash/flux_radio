"""TX16M REG51 sign-invert as a high-speed ONE-register binary-FM source.

Emulator cannot emit RF. Synthetic discriminator verifies the fixed
spectrum-window / negative control scorer BEFORE any physical TX.
"""
from pathlib import Path
import sys
import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests"),str(ROOT/"tools")]
from modem import k6mod
from test_k6_i2s import run,need_clang
from k6_tx16m_polsrc_rf_analyze import (
    FS_PROC,FIRST_S,OFF_START,CONTROL_DUR,OFF_END,
    N_BURST,SOURCE_DELAY,layout,analyze_f,qualify,LIMITS
)
from k6_tx16a_subaudio_rf_analyze import detect_pa_rise

SOURCE=ROOT/"c/k6/mod/tx16m_polsrc_toggle.c"
REG={0:0x4829,0x67:0x0080,0x07:0x61ce,0x08:0,
     0x51:0,0x52:0x0292,0x70:0,0x71:0}

def wrapper(tmp_path,rf=False,fixture=True,watchdog=True):
    p=tmp_path/f"tx16m-{rf}-{fixture}-{watchdog}.c"
    p.write_text(
        "#define K6_MODULE_LEVEL 3\n"
        "#define TX16M_BENCH_ENABLE 1\n"
        f"#define TX16M_RF_ENABLE {int(rf)}\n"
        f"#define TX16M_FIXTURE_ACK {int(fixture)}\n"
        f"#define TX16M_WATCHDOG_ACK {int(watchdog)}\n"
        "#define TX16M_HZ 433500000u\n"
        f'#include "{SOURCE}"\n')
    return p

@need_clang
@pytest.mark.parametrize("rf",[False,True])
def test_source_exact_single_reg51_write_per_fast_symbol(tmp_path,rf):
    p=wrapper(tmp_path,rf=rf)
    code,entry=k6mod.build(str(p))
    assert entry==0 and len(code)<4096
    tx={}
    ret,said,after,writes=run(
        dict(REG),src=str(p),level=3,rx_hz=433500000,
        tx=tx,write_us=150,count=170_000_000)
    assert ret==88 and said[-1].startswith("tx16m 88 DCS polarity"),said
    assert tx["log"][0][:2]==("tx_on",1800)
    assert tx["log"][-1][0]=="tx_off"
    assert [x[1] for x in tx["log"] if x[0]=="tx_pa"]==(
        [0,1,0] if rf else [0,0])
    assert [v for r,v,t in tx["w"] if r==0x08]==[0x0fff,0x87ff]
    assert [v for r,v,t in tx["w"] if r==0x07]==[0x0ad7]
    expected=[0,0x8032,0xa032,0x8032,0xa032]
    for n in N_BURST:
        expected.extend(0x8032 if j%2==0 else 0xa032
                        for j in range(n))
    expected.extend([0,0,0])
    reg51=[v for r,v,t in tx["w"] if r==0x51]
    assert reg51==expected, (len(reg51),len(expected),reg51[:8])
    assert tx["log"][-1][2]<1_800_000
    assert all(reg not in (0x30,0x33,0x36,0x37,0x38,0x39,0x40,0x5f)
               for reg,v,t in tx["w"])
    for reg in (0x51,0x52,0x70,0x71):
        assert after[reg]==REG[reg]

@need_clang
@pytest.mark.parametrize("fixture,watchdog",[(False,True),(True,False),(False,False)])
def test_compile_requires_dummy_load_and_watchdog(tmp_path,fixture,watchdog):
    with pytest.raises(Exception):
        k6mod.build(str(wrapper(tmp_path,rf=True,fixture=fixture,watchdog=watchdog)))

@need_clang
def test_inert_source_never_keys():
    tx={}
    ret,said,after,writes=run(dict(REG),src=str(SOURCE),level=3,
                               rx_hz=433500000,tx=tx)
    assert ret==-9 and not tx.get("log")

@need_clang
@pytest.mark.parametrize("update,hz,expected",[
    ({0:0x4819},433500000,-6),
    ({0x67:0x0130},433500000,-7),
    ({},144390000,-2),
    ({0x51:0x8032},433500000,-13),
])
def test_refuse_wrong_chip_occupancy_vfo_or_foreign_DCS(tmp_path,update,hz,expected):
    r=dict(REG);r.update(update);tx={}
    ret,said,after,writes=run(r,src=str(wrapper(tmp_path,rf=True)),
                              level=3,rx_hz=hz,tx=tx,write_us=150)
    assert ret==expected,said
    if expected==-13:
        assert tx["log"][-1][0]=="tx_off"
        assert after[0x51]==0x8032


def synthetic(*,dynamic=True,signed_controls=True,seed=162):
    rng=np.random.default_rng(seed)
    onset=.813
    t=FIRST_S+np.arange(int(1.90*FS_PROC))/FS_PROC
    f=300+rng.normal(0,18,len(t))
    mag=np.full(len(t),.08)
    off,ctrl,burst,tail=layout(onset)
    mag[(t>=onset)&(t<tail[1])]=5.
    for a,b,normal in ctrl:
        mask=(t>=a)&(t<b)
        f[mask]+=620 if (normal or not signed_controls) else -620
    for a,b,n,d in burst:
        mask=(t>=a)&(t<b)
        if dynamic:
            ix=np.floor((t[mask]-a)/d).astype(int)
            f[mask]+=np.where(ix%2==0,620,-620)
        else:
            f[mask]+=620
    return f,mag,onset

def test_polarity_source_synthetic_control_and_fast_spectral_positive():
    f,mag,start=synthetic()
    pa=detect_pa_rise(mag)
    score=analyze_f(f,pa["pa_rise_s"])
    q=qualify(score,pa)
    assert q["verdict"]=="polarity_FM_toggle_through_2p5ms_verified",q
    assert len(score["bursts"])==4
    assert all(q["spectral_tiers_10_5_2p5ms_qualified"])
    assert abs(score["signed_FM_level_difference_hz"])>1200

def test_source_controls_cannot_succeed_without_sign_change():
    f,mag,start=synthetic(signed_controls=False)
    pa=detect_pa_rise(mag)
    q=qualify(analyze_f(f,pa["pa_rise_s"]),pa)
    assert q["verdict"]=="no_qualified_dcs_polarity_RF"

def test_fixed_source_during_bursts_cannot_fake_alternating_FM():
    f,mag,start=synthetic(dynamic=False)
    pa=detect_pa_rise(mag)
    q=qualify(analyze_f(f,pa["pa_rise_s"]),pa)
    assert q["verdict"]!="polarity_FM_toggle_through_2p5ms_verified"

def test_scorer_readonly_and_no_bit_payload_claims():
    s=(ROOT/"tools/k6_tx16m_polsrc_rf_analyze.py").read_text()
    for forbidden in ("RtlCapture(","open_port(","run_module(",
                      "import serial","fd_write("):
        assert forbidden not in s
    assert LIMITS["minimum_pa_duration_s"]==1.03
    assert "reliable_arbitrary_payload_at_burst_rates_not_proven=True" in s

@pytest.mark.parametrize("run",("01","02"))
def test_physical_reg51_frequency_flip_when_available(run):
    p=Path.home()/( "flux-bench/tx-injection-20261122/tone-oscillator/"
                    f"tx16m-polsrc-run{run}.npy")
    if not p.exists():pytest.skip("TX16M physical RF not yet captured")
    from k6_tx16m_polsrc_rf_analyze import analyze_file
    a=analyze_file(p)
    assert a["source_iq_sha256"]
    assert a["RF"]["pa_duration_s"]>=1.03
    assert len(a["scores"]["bursts"])==4
