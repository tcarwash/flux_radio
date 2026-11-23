"""TX-15G fixed-tone REG70 gain changes and held-out RF transfer analysis."""
from pathlib import Path
import sys
import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests"),str(ROOT/"tools")]
from modem import k6mod
from test_k6_i2s import run,need_clang
from k6_tx15g_gain_analyze import GAINS,PILOT,HOLDOUT,LIMITS,analyze_f
from k6_tx_tone_rf_analyze import FS_PROC
from k6_tx16a_subaudio_rf_analyze import FIRST_S

SOURCE=ROOT/"c/k6/mod/tx15g_tone_gain.c"
SOURCE_50HZ=ROOT/"c/k6/mod/tx15g_tone_gain_50hz_rf.c"
SOURCE_100HZ=ROOT/"c/k6/mod/tx15g_tone_gain_100hz_rf.c"
INIT={0:0x4829,0x67:0x0080,0x07:0x61ce,0x51:0,0x52:0x0292,
      0x40:0x3516,0x70:0,0x71:0}

def wrapper(tmp_path,rf=False,fixture=True,watchdog=True,event_us=25000):
    p=tmp_path/f"tx15g-{rf}-{fixture}-{watchdog}.c"
    p.write_text("#define TX15G_BENCH_ENABLE 1\n"+
        f"#define TX15G_RF_ENABLE {int(rf)}\n"+
        f"#define TX15G_FIXTURE_ACK {int(fixture)}\n"+
        f"#define TX15G_WATCHDOG_ACK {int(watchdog)}\n"+
        "#define TX15G_HZ 433500000u\n"+
        f"#define TX15G_EVENT_US {event_us}u\n"+f'#include "{SOURCE}"\n')
    return p

@need_clang
@pytest.mark.parametrize("rf",[False,True])
def test_module_changes_only_tone_gain_and_restores(tmp_path,rf):
    p=wrapper(tmp_path,rf=rf);code,entry=k6mod.build(str(p))
    assert 0<len(code)<4096 and entry==0
    if rf:
        import hashlib
        assert hashlib.sha256(code).hexdigest()=="a9c45f05378229325942ba448fcddfce04547dc68469a532b7676ed9b5473793"
    tx={};ret,said,after,writes=run(dict(INIT),src=str(p),level=3,
        rx_hz=433500000,tx=tx,write_us=160,count=150_000_000)
    assert ret==48 and said[-1]=="tx15g 48 tone-gain events complete"
    assert tx["log"][0][:2]==("tx_on",1800) and tx["log"][-1][0]=="tx_off"
    assert [x[1] for x in tx["log"] if x[0]=="tx_pa"]==([0,1,0] if rf else [0,0])
    g=[v for r,v,t in tx["w"] if r==0x70]
    expected=[0x8000]+[(0 if x==0 else 0x8000|(x<<8)) for x in GAINS]+[0,0,0]
    assert g==expected
    assert [v for r,v,t in tx["w"] if r==0x71]==[11356,0]
    assert not any(r==0x40 for r,v,t in tx["w"])
    assert all(r not in (0x30,0x33,0x36,0x37,0x38,0x39,0x5f) for r,v,t in tx["w"])
    for r in (0x07,0x40,0x51,0x52,0x70,0x71):assert after[r]==INIT[r]
    assert tx["log"][-1][2]<1_800_000

@need_clang
def test_50hz_build_and_execution_are_frozen(tmp_path):
    code,entry=k6mod.build(str(SOURCE_50HZ))
    import hashlib
    assert k6mod.source_level(str(SOURCE_50HZ))==3
    assert hashlib.sha256(code).hexdigest()=="20ebac2ae1115f2739ce12937dffe9f83a3cbcdf8c15fb62ec96e63c1359560c"
    tx={};ret,said,after,writes=run(dict(INIT),src=str(SOURCE_50HZ),level=3,
        rx_hz=433500000,tx=tx,write_us=160,count=150_000_000)
    assert ret==48 and said[-1]=="tx15g 48 tone-gain events complete"
    assert tx["log"][0][:2]==("tx_on",1800) and tx["log"][-1][0]=="tx_off"
    assert [x[1] for x in tx["log"] if x[0]=="tx_pa"]==[0,1,0]
    assert [v for r,v,t in tx["w"] if r==0x70]==[0x8000]+[
        0 if x==0 else 0x8000|(x<<8) for x in GAINS]+[0,0,0]
    assert not any(r==0x40 for r,v,t in tx["w"])
    assert all(after[r]==INIT[r] for r in (0x07,0x40,0x51,0x52,0x70,0x71))

@need_clang
def test_100hz_build_and_execution_are_frozen(tmp_path):
    code,entry=k6mod.build(str(SOURCE_100HZ))
    import hashlib
    assert hashlib.sha256(code).hexdigest()=="305e4068c2b0b1a569880f3fd35850cb0d6e35ddc0b860d7dbf3cfd44615cb02"
    assert entry==0 and k6mod.source_level(str(SOURCE_100HZ))==3
    tx={};ret,said,after,writes=run(dict(INIT),src=str(SOURCE_100HZ),level=3,
        rx_hz=433500000,tx=tx,write_us=160,count=150_000_000)
    assert ret==48 and said[-1]=="tx15g 48 tone-gain events complete"
    assert tx["log"][0][:2]==("tx_on",1800) and tx["log"][-1][0]=="tx_off"
    assert [x[1] for x in tx["log"] if x[0]=="tx_pa"]==[0,1,0]
    assert not any(r==0x40 for r,v,t in tx["w"])
    assert all(after[r]==INIT[r] for r in (0x07,0x40,0x51,0x52,0x70,0x71))

@need_clang
@pytest.mark.parametrize("fixture,watchdog",[(False,True),(True,False),(False,False)])
def test_rf_build_requires_two_acknowledgments(tmp_path,fixture,watchdog):
    with pytest.raises(Exception):k6mod.build(str(wrapper(tmp_path,rf=True,fixture=fixture,watchdog=watchdog)))

@need_clang
def test_inert_default():
    tx={};ret,said,_,_=run(dict(INIT),src=str(SOURCE),level=3,rx_hz=433500000,tx=tx)
    assert ret==-9 and "inert" in said[-1] and not tx.get("log")

@need_clang
@pytest.mark.parametrize("override,hz,result",[({0:0x4819},433500000,-6),({},144390000,-2),
    ({0x67:0x0140},433500000,-7),({0x40:0x3515},433500000,-13),({0x51:0x8032},433500000,-13)])
def test_refuse_wrong_chip_frequency_busy_or_modified_source(tmp_path,override,hz,result):
    regs=dict(INIT);regs.update(override);tx={}
    ret,_,_,_=run(regs,src=str(wrapper(tmp_path,rf=True)),level=3,rx_hz=hz,tx=tx,write_us=160)
    assert ret==result and not any(x[0]=="tx_pa" and x[1]==1 for x in tx.get("log",[]))

def synthetic(*,responsive=True,period=.0252):
    t=FIRST_S+np.arange(round(2.5*FS_PROC))/FS_PROC
    onset=.81;rng=np.random.default_rng(122)
    f=np.full(len(t),220.,float)+rng.normal(0,4,len(t))
    mag=np.full(len(t),.1);mag[(t>=onset)&(t<onset+1.55)]=5.
    for i,g in enumerate(GAINS):
        a=onset+i*period;b=a+period
        m=(t>=a)&(t<b)
        gain=g if responsive else 40
        f[m]+=gain*9*np.sin(2*np.pi*1091*t[m])
    return f,mag

def test_synthetic_gain_vector_fit_uses_pilot_and_predicts_heldout():
    f,mag=synthetic();r=analyze_f(f,mag)
    assert r["qualification"]["qualified"],r["qualification"]
    assert abs(r["pilot_fit"]["period_s"]-.0252)<=.0001
    assert r["qualification"]["heldout_normalized_rmse"]<.03
    assert r["rf_amplitude_control_demonstrated"] is False

def test_v4_50hz_scorer_qualifies_a_timing_offset_and_predicts_holdout():
    from k6_tx15g_gain_analyze_v4 import analyze_f as analyze_v4,GAINS as GAIN_V4,LIMITS as LIMITS_V4
    t=FIRST_S+np.arange(round(2.2*FS_PROC))/FS_PROC;onset=.81
    rng=np.random.default_rng(122);f=np.full(len(t),220.,float)+rng.normal(0,4,len(t))
    mag=np.full(len(t),.1);mag[(t>=onset)&(t<onset+1.02)]=5.
    for i,g in enumerate(GAIN_V4):
        m=(t>=onset+i*.0202)&(t<onset+(i+1)*.0202)
        f[m]+=g*9*np.sin(2*np.pi*1091*t[m])
    r=analyze_v4(f,mag)
    assert r["qualification"]["qualified"],r["qualification"]
    assert abs(r["pilot_fit"]["period_s"]-.0202)<=.0001
    assert r["qualification"]["heldout_normalized_rmse"]<.03
    assert LIMITS_V4["accepted_event_period_s"]==[.019,.0215]
    assert r["rf_amplitude_control_demonstrated"] is False

def test_v5_protocol_aligned_scorer_qualifies_same_synthetic_vector():
    from k6_tx15g_gain_analyze_v5 import analyze_f as analyze_v5,GAINS as GAIN_V5
    t=FIRST_S+np.arange(round(2.2*FS_PROC))/FS_PROC;onset=.81
    rng=np.random.default_rng(122);f=np.full(len(t),220.,float)+rng.normal(0,4,len(t))
    mag=np.full(len(t),.1);mag[(t>=onset)&(t<onset+1.02)]=5.
    for i,g in enumerate(GAIN_V5):
        m=(t>=onset+i*.0202)&(t<onset+(i+1)*.0202)
        f[m]+=g*9*np.sin(2*np.pi*1091*t[m])
    r=analyze_v5(f,mag)
    assert r["qualification"]["qualified"],r["qualification"]
    assert r["rf_amplitude_control_demonstrated"] is False

def test_v6_100hz_convolved_pilot_model_recovers_clock_and_holdout():
    from k6_tx15g_gain_analyze_v6 import analyze_f as analyze_v6,GAINS as GAIN_V6
    t=FIRST_S+np.arange(round(2.0*FS_PROC))/FS_PROC;onset=.81
    rng=np.random.default_rng(3);f=np.full(len(t),220.,float)+rng.normal(0,2,len(t))
    mag=np.full(len(t),.1);mag[(t>=onset)&(t<onset+.54)]=4.
    for i,g in enumerate(GAIN_V6):
        m=(t>=onset+i*.0102)&(t<onset+(i+1)*.0102)
        f[m]+=(10+g*8)*np.sin(2*np.pi*1091*t[m])
    r=analyze_v6(f,mag)
    assert r["qualification"]["qualified"],r["qualification"]
    assert abs(r["pilot_fit"]["period_s"]-.0102)<.00005
    assert r["qualification"]["heldout_normalized_rmse"]<.04
    assert r["rf_amplitude_control_demonstrated"] is False

def test_run06_preserves_v4_failure_and_documents_scoring_discrepancy():
    import json
    report=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator/tx15g-gain-run06-score-v4.json"
    if not report.exists():pytest.skip("TX15G v4 RF not yet captured")
    r=json.loads(report.read_text());q=r["qualification"]
    assert not q["qualified"]
    assert r["pilot_fit"]["repeat_error"]>.06
    assert q["gain60_repeat_relative_difference"]<.15
    assert q["heldout_normalized_rmse"]<.12
    assert q["heldout_max_abs_error_fullscale"]<.22
    assert q["zero_gain_leakage_fraction"]<.10

@pytest.mark.parametrize("run",("07","08"))
def test_v5_new_rf_replications_pass_and_restore(run):
    import hashlib,json
    archive=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator"
    iq=archive/f"tx15g-gain-run{run}.npy"
    if not iq.exists():pytest.skip("TX15G v5 RF capture not yet made")
    r=json.loads((archive/f"tx15g-gain-run{run}-score-v5.json").read_text())
    with iq.open("rb") as fp:assert hashlib.file_digest(fp,"sha256").hexdigest()==r["iq_sha256"]
    assert r["qualification"]["qualified"]
    tx=json.loads((archive/f"tx15g-gain-run{run}.json").read_text())["hardware_lab_transaction"]
    assert tx["transmission_confirmed_by_firmware"]
    assert tx["original_module_restored"] and tx["original_radio_frequency_restored"]
    assert tx["new_test_code_sha256"]=="20ebac2ae1115f2739ce12937dffe9f83a3cbcdf8c15fb62ec96e63c1359560c"

@pytest.mark.parametrize("run",("09","10"))
def test_v6_100hz_captures_preserve_nonqualification_and_restore(run):
    import hashlib,json
    archive=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator"
    iq=archive/f"tx15g-gain-run{run}.npy"
    if not iq.exists():pytest.skip("TX15G v6 RF capture not yet made")
    r=json.loads((archive/f"tx15g-gain-run{run}-score-v6.json").read_text())
    with iq.open("rb") as fp:assert hashlib.file_digest(fp,"sha256").hexdigest()==r["iq_sha256"]
    assert not r["qualification"]["qualified"]
    assert r["qualification"]["limits"]["max_zero_gain_leakage_fullscale"]==.10
    tx=json.loads((archive/f"tx15g-gain-run{run}.json").read_text())["hardware_lab_transaction"]
    assert tx["transmission_confirmed_by_firmware"]
    assert tx["original_module_restored"] and tx["original_radio_frequency_restored"]
    assert tx["new_test_code_sha256"]=="305e4068c2b0b1a569880f3fd35850cb0d6e35ddc0b860d7dbf3cfd44615cb02"

def test_constant_rf_tone_does_not_pass_gain_modulation():
    f,mag=synthetic(responsive=False);r=analyze_f(f,mag)
    assert not r["qualification"]["qualified"]

def test_analyzer_is_offline_only_and_holdout_is_fixed():
    text=(ROOT/"tools/k6_tx15g_gain_analyze.py").read_text()
    for bad in ("RtlCapture(","open_port(","run_module(","mutate_library(","import serial"):
        assert bad not in text
    assert len(PILOT)==16 and len(HOLDOUT)==32 and len(GAINS)==48
    assert LIMITS["max_holdout_nrmse_fullscale"]==.12

def test_first_rf_capture_preserves_zero_gain_leakage_failure():
    import hashlib,json
    archive=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator"
    iq=archive/"tx15g-gain-run01.npy"
    if not iq.exists():pytest.skip("TX15G RF not yet captured")
    report=json.loads((archive/"tx15g-gain-run01-score-v1.json").read_text())
    with iq.open("rb") as fp:assert hashlib.file_digest(fp,"sha256").hexdigest()==report["iq_sha256"]
    assert not report["qualification"]["qualified"]
    assert report["qualification"]["heldout_normalized_rmse"]<.05
    assert report["qualification"]["zero_gain_leakage_fraction"]>.25

def test_second_rf_capture_uses_disabled_word_and_frozen_transfer():
    import hashlib,json
    archive=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator"
    iq=archive/"tx15g-gain-run02.npy"
    if not iq.exists():pytest.skip("TX15G v2 RF not yet captured")
    r=json.loads((archive/"tx15g-gain-run02-score-v2.json").read_text())
    with iq.open("rb") as fp:assert hashlib.file_digest(fp,"sha256").hexdigest()==r["iq_sha256"]
    assert r["qualification"]["qualified"]
    assert r["qualification"]["zero_gain_leakage_fraction"]<=.10
    assert r["qualification"]["heldout_normalized_rmse"]<=.12

def test_v2_third_capture_preserves_original_clock_fit_failure():
    import hashlib,json
    archive=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator"
    iq=archive/"tx15g-gain-run03.npy"
    if not iq.exists():pytest.skip("TX15G v2 repeat not yet captured")
    r=json.loads((archive/"tx15g-gain-run03-score-v2.json").read_text())
    with iq.open("rb") as fp:assert hashlib.file_digest(fp,"sha256").hexdigest()==r["iq_sha256"]
    assert not r["qualification"]["qualified"]
    assert r["qualification"]["heldout_normalized_rmse"]>.20

@pytest.mark.parametrize("run",("04","05"))
def test_v3_pilot_edge_fit_and_heldout_transfer_on_new_rf(run):
    archive=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator"
    iq=archive/f"tx15g-gain-run{run}.npy"
    if not iq.exists():pytest.skip("TX15G v3 pilot-edge-fit capture not yet made")
    from k6_tx15g_gain_analyze import analyze_file
    r=analyze_file(iq);q=r["qualification"]
    assert q["qualified"],q
    assert r["pilot_fit"]["edge_error"]<=LIMITS["maximum_pilot_edge_fit_nrmse"]
    assert q["zero_gain_leakage_fraction"]<=.10
    assert q["heldout_normalized_rmse"]<=.12
