"""TX16N one-register polarity-FM 40-bit held-out payload tests."""
from pathlib import Path
import hashlib
import json
import sys

import numpy as np
import pytest
from scipy.signal import butter,sosfiltfilt

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests"),str(ROOT/"tools")]
from modem import k6mod
from test_k6_i2s import run,need_clang
from k6_tx16n_polsrc_payload_analyze import (
    MESSAGE,PAYLOAD_BITS,PREAMBLE_BITS,FS_PROC,score_f,qualify,LIMITS,
)

SOURCE=ROOT/"c/k6/mod/tx16n_polsrc_payload.c"
SOURCE_310_GUARD=ROOT/"c/k6/mod/tx16n_polsrc_payload_310_guard_rf.c"
SOURCE_N0CALL=ROOT/"c/k6/mod/tx16n_polsrc_payload_n0call_310_guard_rf.c"
SOURCE_N0CALL73=ROOT/"c/k6/mod/tx16n_polsrc_payload_n0call73_310_guard_rf.c"
SOURCE_N0CALL73_320=ROOT/"c/k6/mod/tx16n_polsrc_payload_n0call73_320_guard_rf.c"
SOURCE_N0CALL73_320_SYNC=ROOT/"c/k6/mod/tx16n_polsrc_payload_n0call73_320_sync_rf.c"
SOURCE_N0CALL73_315=ROOT/"c/k6/mod/tx16n_polsrc_payload_n0call73_315_guard_rf.c"
SOURCE_N0CALL73_3155=ROOT/"c/k6/mod/tx16n_polsrc_payload_n0call73_3155_guard_rf.c"
SOURCE_N0CALL73_316=ROOT/"c/k6/mod/tx16n_polsrc_payload_n0call73_316_guard_rf.c"
SOURCE_N0CALL73_316_LONGPRE=ROOT/"c/k6/mod/tx16n_polsrc_payload_n0call73_316_longpre_rf.c"
SOURCE_N0CALL73_3165_LONGPRE=ROOT/"c/k6/mod/tx16n_polsrc_payload_n0call73_3165_longpre_rf.c"
SOURCE_N0CALL73_3162_LONGPRE=ROOT/"c/k6/mod/tx16n_polsrc_payload_n0call73_3162_longpre_rf.c"
SOURCE_N0CALL73_3164_LONGPRE=ROOT/"c/k6/mod/tx16n_polsrc_payload_n0call73_3164_longpre_rf.c"
INIT={0:0x4829,0x67:0x0080,0x07:0x61ce,0x08:0,0x51:0,
      0x52:0x0292,0x70:0,0x71:0}

def wrapper(tmp_path,rf=False,fixture=True,watchdog=True):
    p=tmp_path/f"tx16n-{rf}-{fixture}-{watchdog}.c"
    p.write_text("#define K6_MODULE_LEVEL 3\n#define TX16N_BENCH_ENABLE 1\n"+
        f"#define TX16N_RF_ENABLE {int(rf)}\n"+
        f"#define TX16N_FIXTURE_ACK {int(fixture)}\n"+
        f"#define TX16N_WATCHDOG_ACK {int(watchdog)}\n"+
        "#define TX16N_HZ 433500000u\n"+
        f'#include "{SOURCE}"\n')
    return p

@need_clang
@pytest.mark.parametrize("rf",[False,True])
def test_exact_payload_uses_single_reg51_write_per_symbol_and_restores(tmp_path,rf):
    p=wrapper(tmp_path,rf=rf)
    code,entry=k6mod.build(str(p))
    assert 0<len(code)<4096 and entry==0
    if rf:
        import hashlib
        assert hashlib.sha256(code).hexdigest()=="0e9014d1d19242d0df83ab55b2d20183aad9c1437a8346ef2f0f4a6ac199b0d7"
    tx={}
    ret,said,after,writes=run(dict(INIT),src=str(p),level=3,
        rx_hz=433500000,tx=tx,write_us=150,count=150_000_000)
    assert ret==40 and said[-1]=="tx16n EAGER 40bit polarity payload complete"
    assert tx["log"][0][:2]==("tx_on",1800) and tx["log"][-1][0]=="tx_off"
    assert [x[1] for x in tx["log"] if x[0]=="tx_pa"]==([0,1,0] if rf else [0,0])
    assert [v for r,v,t in tx["w"] if r==0x07]==[0x0ad7]
    assert [v for r,v,t in tx["w"] if r==0x08]==[
        0x0fff,0x87ff,0x0813,0x8763,0x0fff,0x87ff]
    expected=[0,0x8032]+[0x8032 if b else 0xa032 for b in (1,0,1,0)]
    expected += [0x8032 if b else 0xa032 for b in PREAMBLE_BITS]
    expected += [0x8032 if b else 0xa032 for b in PAYLOAD_BITS]
    expected += [0,0,0]
    assert [v for r,v,t in tx["w"] if r==0x51]==expected
    assert tx["log"][-1][2]<1_800_000
    assert all(r not in (0x30,0x33,0x36,0x37,0x38,0x39,0x40,0x5f)
               for r,v,t in tx["w"])
    for r in (0x51,0x52,0x70,0x71):assert after[r]==INIT[r]

@need_clang
def test_310bps_guard_variant_keeps_payload_and_adds_one_stop_symbol():
    code,entry=k6mod.build(str(SOURCE_310_GUARD))
    assert len(code)==1181 and entry==0
    assert hashlib.sha256(code).hexdigest()=="316171474eb530de1606662b987c9c5aaa856e17835ace94368d2bc2ecc9de17"
    assert k6mod.source_level(str(SOURCE_310_GUARD))==3
    tx={};ret,said,after,writes=run(dict(INIT),src=str(SOURCE_310_GUARD),level=3,
        rx_hz=433500000,tx=tx,write_us=150,count=150_000_000)
    assert ret==40 and said[-1]=="tx16n EAGER 40bit polarity payload complete"
    reg51=[v for r,v,t in tx["w"] if r==0x51]
    expected=[0,0x8032]+[0x8032 if b else 0xa032 for b in (1,0,1,0)]
    expected += [0x8032 if b else 0xa032 for b in PREAMBLE_BITS]
    expected += [0x8032 if b else 0xa032 for b in PAYLOAD_BITS]
    expected += [0x8032,0,0,0]
    assert reg51==expected
    assert tx["log"][-1][2]<1_800_000

@need_clang
def test_48bit_n0call_guard_module_sends_each_heldout_bit_once():
    from k6_tx16n_polsrc_payload_analyze_v13 import PAYLOAD_BITS as N0CALL_BITS
    code,entry=k6mod.build(str(SOURCE_N0CALL))
    assert len(code)==1190 and entry==0
    assert hashlib.sha256(code).hexdigest()=="b17d25c217de553c5cff3f1c83fd2e181120b1c42b6de668e05d5f1ca7b888a1"
    tx={};ret,said,after,writes=run(dict(INIT),src=str(SOURCE_N0CALL),level=3,
        rx_hz=433500000,tx=tx,write_us=150,count=150_000_000)
    assert ret==48 and said[-1]=="tx16n N0CALL 48bit polarity payload complete"
    expected=[0,0x8032]+[0x8032 if b else 0xa032 for b in (1,0,1,0)]
    expected += [0x8032 if b else 0xa032 for b in PREAMBLE_BITS]
    expected += [0x8032 if b else 0xa032 for b in N0CALL_BITS]
    expected += [0x8032,0,0,0]
    assert [v for r,v,t in tx["w"] if r==0x51]==expected
    assert all(after[r]==INIT[r] for r in (0x51,0x52,0x70,0x71))

@need_clang
def test_64bit_n0call73_guard_module_sends_each_heldout_bit_once():
    from k6_tx16n_polsrc_payload_analyze_v14 import PAYLOAD_BITS as N0CALL73_BITS
    from k6_tx16n_rf_bench import EXPECTED_CODE_SHA256
    code,entry=k6mod.build(str(SOURCE_N0CALL73))
    assert len(code)==1208 and entry==0
    assert hashlib.sha256(code).hexdigest()=="8ed9c4321f5ec12035811ec9865e4d659d12967201e9aac84b1144678bfb50a4"
    assert EXPECTED_CODE_SHA256[(3020,1,0,1)]==hashlib.sha256(code).hexdigest()
    tx={};ret,said,after,writes=run(dict(INIT),src=str(SOURCE_N0CALL73),level=3,
        rx_hz=433500000,tx=tx,write_us=150,count=150_000_000)
    assert ret==64 and said[-1]=="tx16n N0CALL73 64bit polarity payload complete"
    expected=[0,0x8032]+[0x8032 if b else 0xa032 for b in (1,0,1,0)]
    expected += [0x8032 if b else 0xa032 for b in PREAMBLE_BITS]
    expected += [0x8032 if b else 0xa032 for b in N0CALL73_BITS]
    expected += [0x8032,0,0,0]
    assert [v for r,v,t in tx["w"] if r==0x51]==expected
    assert all(after[r]==INIT[r] for r in (0x51,0x52,0x70,0x71))

@need_clang
def test_320bps_n0call73_guard_module_has_exact_source_hash():
    from k6_tx16n_rf_bench import EXPECTED_CODE_SHA256
    code,entry=k6mod.build(str(SOURCE_N0CALL73_320))
    assert len(code)==1208 and entry==0 and k6mod.source_level(str(SOURCE_N0CALL73_320))==3
    assert hashlib.sha256(code).hexdigest()=="17f0bd1456a949ffdf1d74f3bafb7607f9b790f68e5667488eda99a9b26344a6"
    assert EXPECTED_CODE_SHA256[(2915,1,0,1)]==hashlib.sha256(code).hexdigest()

@need_clang
def test_v17_intermediate_rate_module_has_exact_source_hash():
    from k6_tx16n_rf_bench import EXPECTED_CODE_SHA256
    code,entry=k6mod.build(str(SOURCE_N0CALL73_315))
    assert len(code)==1208 and entry==0 and k6mod.source_level(str(SOURCE_N0CALL73_315))==3
    digest=hashlib.sha256(code).hexdigest()
    assert digest=="4102582653f5cddb4caf480a8cf0e7855744b379aee4d563df6bc9817b51b412"
    assert EXPECTED_CODE_SHA256[(2970,1,0,1)]==digest

@need_clang
def test_v18_boundary_module_has_exact_source_hash():
    from k6_tx16n_rf_bench import EXPECTED_CODE_SHA256
    code,entry=k6mod.build(str(SOURCE_N0CALL73_3155))
    assert len(code)==1208 and entry==0 and k6mod.source_level(str(SOURCE_N0CALL73_3155))==3
    digest=hashlib.sha256(code).hexdigest()
    assert digest=="5b43ba2eaa57d73c84b672e6ee3de24acaae2762e06f63a9fcf524f1c7d49a34"
    assert EXPECTED_CODE_SHA256[(2945,1,0,1)]==digest

@need_clang
def test_v19_midpoint_module_has_exact_source_hash():
    from k6_tx16n_rf_bench import EXPECTED_CODE_SHA256
    code,entry=k6mod.build(str(SOURCE_N0CALL73_316))
    assert len(code)==1208 and entry==0 and k6mod.source_level(str(SOURCE_N0CALL73_316))==3
    digest=hashlib.sha256(code).hexdigest()
    assert digest=="2c5919d2250fed4a283118af6957903b308c3a1f007011e217ea8e6afcc97c1c"
    assert EXPECTED_CODE_SHA256[(2960,1,0,1)]==digest

@need_clang
def test_v20_long_preamble_module_has_exact_source_hash():
    from k6_tx16n_rf_bench import EXPECTED_CODE_SHA256
    code,entry=k6mod.build(str(SOURCE_N0CALL73_316_LONGPRE))
    assert len(code)==1232 and entry==0 and k6mod.source_level(str(SOURCE_N0CALL73_316_LONGPRE))==3
    digest=hashlib.sha256(code).hexdigest()
    assert digest=="3f81667204d6c904861b6e5e79fa44f3a0c10710824be854473f4185f7cb696c"
    assert EXPECTED_CODE_SHA256[(2960,1,0,1,0,1)]==digest

@need_clang
def test_v21_long_preamble_2965_module_has_exact_source_hash():
    from k6_tx16n_rf_bench import EXPECTED_CODE_SHA256
    code,entry=k6mod.build(str(SOURCE_N0CALL73_3165_LONGPRE))
    assert len(code)==1232 and entry==0 and k6mod.source_level(str(SOURCE_N0CALL73_3165_LONGPRE))==3
    digest=hashlib.sha256(code).hexdigest()
    assert digest=="b7307d827e98f817b78d6d16c5a9a1497a5928172204e4b1ac94ebe35fd3aed9"
    assert EXPECTED_CODE_SHA256[(2965,1,0,1,0,1)]==digest

@need_clang
def test_v22_long_preamble_2962_module_has_exact_source_hash():
    from k6_tx16n_rf_bench import EXPECTED_CODE_SHA256
    code,entry=k6mod.build(str(SOURCE_N0CALL73_3162_LONGPRE))
    assert len(code)==1232 and entry==0 and k6mod.source_level(str(SOURCE_N0CALL73_3162_LONGPRE))==3
    digest=hashlib.sha256(code).hexdigest()
    assert digest=="21cdd3af670876c1baf80c3ad5be26d9211ebe4d15d2e08a6fee417515f05223"
    assert EXPECTED_CODE_SHA256[(2962,1,0,1,0,1)]==digest

@need_clang
def test_v23_long_preamble_2964_module_has_exact_source_hash():
    from k6_tx16n_rf_bench import EXPECTED_CODE_SHA256
    code,entry=k6mod.build(str(SOURCE_N0CALL73_3164_LONGPRE))
    assert len(code)==1232 and entry==0 and k6mod.source_level(str(SOURCE_N0CALL73_3164_LONGPRE))==3
    digest=hashlib.sha256(code).hexdigest()
    assert digest=="b0159a0d6e5cb2899fa3688289ce6f3da7df7a70b697b2c6ea3db9e7a4747819"
    assert EXPECTED_CODE_SHA256[(2964,1,0,1,0,1)]==digest

@need_clang
def test_v16_320bps_marker_precedes_heldout_payload_and_restores():
    from k6_tx16n_rf_bench import EXPECTED_CODE_SHA256
    from k6_tx16n_polsrc_payload_analyze_v16 import SYNC_BITS, PAYLOAD_BITS as BITS
    code,entry=k6mod.build(str(SOURCE_N0CALL73_320_SYNC))
    assert len(code)==1252 and entry==0
    digest=hashlib.sha256(code).hexdigest()
    assert digest=="3ca5c3174f28565ca4f894b85bea8dfe02c4dd66a30a9b64af701a08a2826033"
    assert EXPECTED_CODE_SHA256[(2915,1,0,1,1)]==digest
    tx={};ret,said,after,_=run(dict(INIT),src=str(SOURCE_N0CALL73_320_SYNC),level=3,
        rx_hz=433500000,tx=tx,write_us=150,count=150_000_000)
    assert ret==64 and "N0CALL73" in said[-1]
    expected=[0,0x8032]+[0x8032 if b else 0xa032 for b in (1,0,1,0)]
    expected += [0x8032 if b else 0xa032 for b in PREAMBLE_BITS]
    expected += [0x8032 if b else 0xa032 for b in SYNC_BITS]
    expected += [0x8032 if b else 0xa032 for b in BITS]
    expected += [0x8032,0,0,0]
    assert [v for r,v,t in tx["w"] if r==0x51]==expected
    assert tx["log"][-1][2]<1_800_000
    assert all(after[r]==INIT[r] for r in (0x51,0x52,0x70,0x71))

@need_clang
@pytest.mark.parametrize("fixture,watchdog",[(False,True),(True,False),(False,False)])
def test_rf_compile_requires_fixture_and_watchdog(tmp_path,fixture,watchdog):
    with pytest.raises(Exception):k6mod.build(str(wrapper(tmp_path,rf=True,fixture=fixture,watchdog=watchdog)))

@need_clang
def test_source_is_inert_without_bench_macro():
    tx={}
    ret,said,_,_=run(dict(INIT),src=str(SOURCE),level=3,
        rx_hz=433500000,tx=tx)
    assert ret==-9 and not tx.get("log")

def synthetic(*,payload=True,controls=True,reverse=False,seed=16,bitseq=PAYLOAD_BITS,period_s=.00328,prebits=PREAMBLE_BITS):
    rng=np.random.default_rng(seed);pa=.812
    from k6_tx16a_subaudio_rf_analyze import FIRST_S
    t=FIRST_S+np.arange(int(2.0*FS_PROC))/FS_PROC
    f=np.full(len(t),310.,dtype=float)
    # DCS023 training pilot, on its frozen scheduled interval.
    m=(t>=pa+.040)&(t<pa+.240)
    from k6_tx16f_raw_dcs_rf_analyze import bits
    indices=np.floor((t[m]*134.4+11.5)%23).astype(int)
    f[m]+=-540*bits(0x763813,"lsb")[indices]
    if controls:
        for i,b in enumerate((1,0,1,0)):
            a=pa+.240+i*.24021
            m=(t>=a)&(t<a+.240)
            f[m]+=(-1 if reverse else 1)*(600 if b else -600)
    start=pa+1.201
    period=period_s
    for i,b in enumerate(prebits):
        a=start+i*period
        m=(t>=a)&(t<a+period)
        f[m]+=(-1 if reverse else 1)*(600 if b else -600)
    for i,b in enumerate(bitseq):
        a=start+(len(prebits)+i)*period
        m=(t>=a)&(t<a+period)
        value=b if payload else 1-b
        f[m]+=(-1 if reverse else 1)*(600 if value else -600)
    return f+rng.normal(0,18,len(t)),pa

def test_synthetic_heldout_payload_decodes_and_wrong_payload_fails():
    from k6_tx16a_subaudio_rf_analyze import detect_pa_rise
    f,pa=synthetic();s=score_f(f,pa);q=qualify(s,{"pa_duration_s":.84})
    assert s["decoded_ascii"]=="EAGER" and s["payload_bit_errors"]==0,q
    assert q["qualified"] and abs(s["preamble"]["period_s"]-3.28e-3)<=.00005
    f,pa=synthetic(payload=False);s=score_f(f,pa);q=qualify(s,{"pa_duration_s":.84})
    assert s["payload_bit_errors"]>10 and not q["qualified"]
    # Hardware normal/inverted polarity is reversed relative to bit labels;
    # controls must resolve the preamble phase direction.
    f,pa=synthetic(reverse=True);s=score_f(f,pa);q=qualify(s,{"pa_duration_s":.84})
    assert s["decoded_ascii"]=="EAGER" and q["qualified"]

def test_synthetic_six_character_payload_decodes_without_training_on_data():
    from k6_tx16n_polsrc_payload_analyze_v13 import (
        MESSAGE as N0CALL,PAYLOAD_BITS as N0CALL_BITS,score_f as score_v13,qualify as qualify_v13)
    f,pa=synthetic(bitseq=N0CALL_BITS);s=score_v13(f,pa);q=qualify_v13(s,{"pa_duration_s":.90})
    assert s["decoded_ascii"]==N0CALL.decode() and s["payload_bit_errors"]==0,q
    assert q["qualified"] and s["payload_training_excluded"]

def test_synthetic_eight_character_payload_decodes_under_frozen_controls():
    from k6_tx16n_polsrc_payload_analyze_v14 import (
        MESSAGE as N0CALL73,PAYLOAD_BITS as N0CALL73_BITS,score_f as score_v14,qualify as qualify_v14)
    f,pa=synthetic(bitseq=N0CALL73_BITS);s=score_v14(f,pa);q=qualify_v14(s,{"pa_duration_s":.90})
    assert s["decoded_ascii"]==N0CALL73.decode() and s["payload_bit_errors"]==0,q
    assert q["qualified"] and s["payload_bits"]==64 and s["payload_training_excluded"]

def test_synthetic_320bps_eight_character_payload_decodes():
    from k6_tx16n_polsrc_payload_analyze_v15 import (
        MESSAGE as N0CALL73,PAYLOAD_BITS as BITS,score_f as score_v15,qualify as qualify_v15)
    f,pa=synthetic(bitseq=BITS,period_s=.00315);s=score_v15(f,pa);q=qualify_v15(s,{"pa_duration_s":.90})
    assert s["decoded_ascii"]==N0CALL73.decode() and s["payload_bit_errors"]==0,q
    assert q["qualified"] and abs(s["preamble"]["period_s"]-.00315)<=.00005

def test_synthetic_v17_intermediate_rate_payload_decodes():
    from k6_tx16n_polsrc_payload_analyze_v17 import (
        MESSAGE as MSG,PAYLOAD_BITS as BITS,score_f as score_v17,qualify as qualify_v17)
    f,pa=synthetic(bitseq=BITS,period_s=.00320);s=score_v17(f,pa);q=qualify_v17(s,{"pa_duration_s":.90})
    assert s["decoded_ascii"]==MSG.decode() and s["payload_bit_errors"]==0,q
    assert q["qualified"] and s["payload_bits"]==64 and s["payload_training_excluded"]

def test_synthetic_v18_boundary_payload_decodes():
    from k6_tx16n_polsrc_payload_analyze_v18 import (
        MESSAGE as MSG,PAYLOAD_BITS as BITS,score_f as score_v18,qualify as qualify_v18)
    f,pa=synthetic(bitseq=BITS,period_s=.00318);s=score_v18(f,pa);q=qualify_v18(s,{"pa_duration_s":.90})
    assert s["decoded_ascii"]==MSG.decode() and s["payload_bit_errors"]==0,q
    assert q["qualified"] and s["payload_bits"]==64 and s["payload_training_excluded"]

def test_synthetic_v19_midpoint_payload_decodes():
    from k6_tx16n_polsrc_payload_analyze_v19 import (
        MESSAGE as MSG,PAYLOAD_BITS as BITS,score_f as score_v19,qualify as qualify_v19)
    f,pa=synthetic(bitseq=BITS,period_s=.00319);s=score_v19(f,pa);q=qualify_v19(s,{"pa_duration_s":.90})
    assert s["decoded_ascii"]==MSG.decode() and s["payload_bit_errors"]==0,q
    assert q["qualified"] and s["payload_bits"]==64 and s["payload_training_excluded"]

def test_synthetic_v20_long_preamble_fine_clock_payload_decodes():
    from k6_tx16n_polsrc_payload_analyze_v20 import (
        MESSAGE as MSG,PAYLOAD_BITS as BITS,PREAMBLE_BITS as PRE48,
        score_f as score_v20,qualify as qualify_v20)
    f,pa=synthetic(bitseq=BITS,period_s=.00319,prebits=PRE48)
    s=score_v20(f,pa);q=qualify_v20(s,{"pa_duration_s":.90})
    assert s["decoded_ascii"]==MSG.decode() and s["payload_bit_errors"]==0,q
    assert q["qualified"] and len(PRE48)==48 and s["payload_training_excluded"]

def test_synthetic_v21_long_preamble_payload_decodes():
    from k6_tx16n_polsrc_payload_analyze_v21 import (
        MESSAGE as MSG,PAYLOAD_BITS as BITS,PREAMBLE_BITS as PRE48,
        score_f as score_v21,qualify as qualify_v21)
    f,pa=synthetic(bitseq=BITS,period_s=.003185,prebits=PRE48)
    s=score_v21(f,pa);q=qualify_v21(s,{"pa_duration_s":.90})
    assert s["decoded_ascii"]==MSG.decode() and s["payload_bit_errors"]==0,q
    assert q["qualified"] and len(PRE48)==48 and s["payload_training_excluded"]

def test_synthetic_v22_long_preamble_payload_decodes():
    from k6_tx16n_polsrc_payload_analyze_v22 import (
        MESSAGE as MSG,PAYLOAD_BITS as BITS,PREAMBLE_BITS as PRE48,
        score_f as score_v22,qualify as qualify_v22)
    f,pa=synthetic(bitseq=BITS,period_s=.00318,prebits=PRE48)
    s=score_v22(f,pa);q=qualify_v22(s,{"pa_duration_s":.90})
    assert s["decoded_ascii"]==MSG.decode() and s["payload_bit_errors"]==0,q
    assert q["qualified"] and len(PRE48)==48 and s["payload_training_excluded"]

def test_synthetic_v23_long_preamble_payload_decodes():
    from k6_tx16n_polsrc_payload_analyze_v23 import (
        MESSAGE as MSG,PAYLOAD_BITS as BITS,PREAMBLE_BITS as PRE48,
        score_f as score_v23,qualify as qualify_v23)
    f,pa=synthetic(bitseq=BITS,period_s=.003185,prebits=PRE48)
    s=score_v23(f,pa);q=qualify_v23(s,{"pa_duration_s":.90})
    assert s["decoded_ascii"]==MSG.decode() and s["payload_bit_errors"]==0,q
    assert q["qualified"] and len(PRE48)==48 and s["payload_training_excluded"]

def test_v16_synthetic_near_payload_marker_trains_timing_without_data():
    from k6_tx16n_polsrc_payload_analyze_v16 import (
        PAYLOAD_BITS as BITS,SYNC_BITS,score_f as score_v16,qualify as qualify_v16)
    from k6_tx16a_subaudio_rf_analyze import FIRST_S
    rng=np.random.default_rng(20261123);pa=.812;period=.00315
    t=FIRST_S+np.arange(int(2*FS_PROC))/FS_PROC
    f=np.full(len(t),310.)
    from k6_tx16f_raw_dcs_rf_analyze import bits as dcs_bits
    m=(t>=pa+.040)&(t<pa+.240)
    indices=np.floor((t[m]*134.4+11.5)%23).astype(int)
    f[m]+=-540*dcs_bits(0x763813,"lsb")[indices]
    for i,b in enumerate((1,0,1,0)):
        a=pa+.240+i*.24021;m=(t>=a)&(t<a+.240)
        f[m]+=600 if b else -600
    start=pa+1.201
    for i,b in enumerate(PREAMBLE_BITS+SYNC_BITS+tuple(BITS)):
        a=start+i*period;m=(t>=a)&(t<a+period)
        f[m]+=600 if b else -600
    f+=rng.normal(0,18,len(t))
    s=score_v16(f,pa);q=qualify_v16(s,{"pa_duration_s":1.0})
    assert s["decoded_ascii"]=="N0CALL73" and s["payload_bit_errors"]==0,q
    assert q["qualified"] and s["payload_training_excluded"]

def test_decoder_is_read_only_and_payload_does_not_train():
    src=(ROOT/"tools/k6_tx16n_polsrc_payload_analyze.py").read_text()
    for bad in ("RtlCapture(","open_port(","import serial","fd_write(","run_module("):
        assert bad not in src
    assert "payload_training_excluded=True" in src
    assert MESSAGE==b"EAGER" and len(PAYLOAD_BITS)==40
    assert LIMITS["maximum_payload_bit_errors"]==0

@pytest.mark.parametrize("run",("01","02","03","04","05","06","07","08","09","10","11","12","13","14","15"))
def test_captured_rf_if_available(run):
    archive=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator/"
    if run in ("01","02","03"):
        p=archive/f"tx16n-muse-run{run}.npy"
    elif run in ("04","05","06"):
        suffix={"04":"01","05":"02","06":"03"}[run]
        p=archive/f"tx16n-slow-run{suffix}.npy"
    elif run in ("07","08"):
        p=archive/f"tx16n-fast-run{'01' if run=='07' else '02'}.npy"
    elif run in ("09","10"):
        p=archive/f"tx16n-more-run{'01' if run=='09' else '02'}.npy"
    elif run=="11":
        p=archive/"tx16n-quick-run01.npy"
    elif run=="12":
        p=archive/"tx16n-eager-run01.npy"
    elif run in ("13","14"):
        p=archive/f"tx16n-steady-run{'01' if run=='13' else '02'}.npy"
    else:
        p=archive/"tx16n-approach-run01.npy"
    if not p.exists():pytest.skip("TX16N physical RF not captured")
    if run in ("01","02","03","04"):
        # Keep frozen negative reports stable as subsequent source versions change.
        version={"01":"v1","02":"v1","03":"v3","04":"v4","05":"v5","06":"v5"}[run]
        prefix="tx16n-muse" if run in ("01","02","03") else "tx16n-slow"
        suffix={"01":"01","02":"02","03":"03","04":"01"}[run]
        report=json.loads((archive/f"{prefix}-run{suffix}-score-{version}.json").read_text())
        with p.open("rb") as fp:digest=hashlib.file_digest(fp,"sha256").hexdigest()
        assert digest==report["iq_sha256"]
        assert not report["qualification"]["qualified"]
        if run=="01":
            assert report["score"]["payload_bit_errors"]==20
            assert report["score"]["decoded_ascii"]=="....."
        elif run=="02":
            assert report["score"]["payload_bit_errors"]==17
            assert report["score"]["FM_level_separation_hz"]<50
            assert report["score"]["preamble"]["period_s"]<.0028
        else:
            if run=="03":
                assert report["score"]["payload_bit_errors"]==20
                assert report["score"]["FM_level_separation_hz"]>1200
                assert abs(report["score"]["preamble"]["period_s"]-.003)<1e-6
                assert report["qualification"]["controls_qualified"]
                assert report["qualification"]["preamble_timing_qualified"]
            elif run=="04":
                assert report["score"]["payload_bit_errors"]==23
                assert report["qualification"]["controls_qualified"]
                assert report["qualification"]["preamble_timing_qualified"]
                assert report["score"]["decoded_bits"]=="0"+report["score"]["expected_bits"][:-1]
    elif run in ("05","06"):
        report=json.loads((archive/f"tx16n-slow-run{'02' if run=='05' else '03'}-score-v5.json").read_text())
        with p.open("rb") as fp:digest=hashlib.file_digest(fp,"sha256").hexdigest()
        assert digest==report["iq_sha256"]
        assert report["qualification"]["qualified"]
        assert report["score"]["decoded_ascii"]=="SLOW!"
        assert report["score"]["payload_bit_errors"]==0
    elif run in ("07","08"):
        report=json.loads((archive/f"tx16n-fast-run{'01' if run=='07' else '02'}-score-v6.json").read_text())
        with p.open("rb") as fp:digest=hashlib.file_digest(fp,"sha256").hexdigest()
        assert digest==report["iq_sha256"]
        assert report["qualification"]["qualified"]
        assert report["score"]["decoded_ascii"]=="FAST!"
        assert report["score"]["payload_bit_errors"]==0
    elif run in ("09","10"):
        report=json.loads((archive/f"tx16n-more-run{'01' if run=='09' else '02'}-score-v7.json").read_text())
        with p.open("rb") as fp:digest=hashlib.file_digest(fp,"sha256").hexdigest()
        assert digest==report["iq_sha256"]
        assert report["qualification"]["qualified"]
        assert report["score"]["decoded_ascii"]=="MORE!"
        assert report["score"]["payload_bit_errors"]==0
    elif run=="11":
        report=json.loads((archive/"tx16n-quick-run01-score-v8.json").read_text())
        with p.open("rb") as fp:digest=hashlib.file_digest(fp,"sha256").hexdigest()
        assert digest==report["iq_sha256"]
        assert not report["qualification"]["qualified"]
        assert report["score"]["payload_bit_errors"]==9
        assert report["qualification"]["controls_qualified"]
        assert report["qualification"]["preamble_timing_qualified"]
    elif run=="12":
        report=json.loads((archive/"tx16n-eager-run01-score-v9.json").read_text())
        with p.open("rb") as fp:digest=hashlib.file_digest(fp,"sha256").hexdigest()
        assert digest==report["iq_sha256"]
        assert not report["qualification"]["qualified"]
        assert report["score"]["payload_bit_errors"]==7
        assert report["qualification"]["controls_qualified"]
        assert report["qualification"]["preamble_timing_qualified"]
    elif run in ("13","14"):
        report=json.loads((archive/f"tx16n-steady-run{'01' if run=='13' else '02'}-score-v10.json").read_text())
        with p.open("rb") as fp:digest=hashlib.file_digest(fp,"sha256").hexdigest()
        assert digest==report["iq_sha256"]
        assert not report["qualification"]["qualified"]
        assert report["score"]["decoded_ascii"]=="EAGES"
        assert report["score"]["payload_bit_errors"]==1
        assert report["qualification"]["controls_qualified"]
        assert report["qualification"]["preamble_timing_qualified"]
    elif run=="15":
        report=json.loads((archive/"tx16n-approach-run01-score-v11.json").read_text())
        with p.open("rb") as fp:digest=hashlib.file_digest(fp,"sha256").hexdigest()
        assert digest==report["iq_sha256"]
        assert not report["qualification"]["qualified"]
        assert report["score"]["payload_bit_errors"]==10
        assert report["qualification"]["controls_qualified"]
        assert report["qualification"]["preamble_timing_qualified"]
    else:
        from k6_tx16n_polsrc_payload_analyze import analyze_file
        result=analyze_file(p)
        assert result["qualification"]["qualified"]
        assert result["score"]["decoded_ascii"]=="EAGER"

@pytest.mark.parametrize("run",("01","02"))
def test_v12_310bps_guarded_rf_payload(run):
    archive=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator"
    iq=archive/f"tx16n-guard-run{run}.npy"
    if not iq.exists():pytest.skip("TX16N v12 RF capture not yet made")
    from k6_tx16n_polsrc_payload_analyze_v12 import analyze_file as analyze_v12
    result=analyze_v12(iq)
    frozen=json.loads((archive/f"tx16n-guard-run{run}-score-v12.json").read_text())
    assert frozen["iq_sha256"]==result["iq_sha256"]
    assert frozen["qualification"]["qualified"]
    assert result["qualification"]["qualified"],result["qualification"]
    assert result["score"]["decoded_ascii"]=="EAGER"
    tx=json.loads((archive/f"tx16n-guard-run{run}.json").read_text())["hardware_lab_transaction"]
    assert tx["transmission_confirmed_by_firmware"]
    assert tx["original_module_restored"] and tx["original_radio_frequency_restored"]
    assert tx["new_test_code_sha256"]=="316171474eb530de1606662b987c9c5aaa856e17835ace94368d2bc2ecc9de17"

@pytest.mark.parametrize("run",("01","02"))
def test_v13_n0call_48bit_guarded_rf_payload(run):
    archive=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator"
    iq=archive/f"tx16n-n0call-run{run}.npy"
    if not iq.exists():pytest.skip("TX16N v13 RF capture not yet made")
    from k6_tx16n_polsrc_payload_analyze_v13 import analyze_file as analyze_v13
    result=analyze_v13(iq)
    frozen=json.loads((archive/f"tx16n-n0call-run{run}-score-v13.json").read_text())
    assert frozen["iq_sha256"]==result["iq_sha256"]
    assert frozen["qualification"]["qualified"] and result["qualification"]["qualified"]
    assert result["score"]["decoded_ascii"]=="N0CALL"
    assert result["score"]["payload_bits"]==48 and result["score"]["payload_bit_errors"]==0
    tx=json.loads((archive/f"tx16n-n0call-run{run}.json").read_text())["hardware_lab_transaction"]
    assert tx["transmission_confirmed_by_firmware"]
    assert tx["original_module_restored"] and tx["original_radio_frequency_restored"]
    assert tx["new_test_code_sha256"]=="b17d25c217de553c5cff3f1c83fd2e181120b1c42b6de668e05d5f1ca7b888a1"

@pytest.mark.parametrize("run",("01","02"))
def test_v14_n0call73_64bit_guarded_rf_payload(run):
    archive=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator"
    iq=archive/f"tx16n-n0call73-run{run}.npy"
    if not iq.exists():pytest.skip("TX16N v14 RF capture not yet made")
    from k6_tx16n_polsrc_payload_analyze_v14 import analyze_file as analyze_v14
    result=analyze_v14(iq)
    frozen=json.loads((archive/f"tx16n-n0call73-run{run}-score-v14.json").read_text())
    assert frozen["iq_sha256"]==result["iq_sha256"]
    assert frozen["qualification"]["qualified"] and result["qualification"]["qualified"]
    assert result["score"]["decoded_ascii"]=="N0CALL73"
    assert result["score"]["payload_bits"]==64 and result["score"]["payload_bit_errors"]==0
    tx=json.loads((archive/f"tx16n-n0call73-run{run}.json").read_text())["hardware_lab_transaction"]
    assert tx["transmission_confirmed_by_firmware"]
    assert tx["original_module_restored"] and tx["original_radio_frequency_restored"]
    assert tx["new_test_code_sha256"]=="8ed9c4321f5ec12035811ec9865e4d659d12967201e9aac84b1144678bfb50a4"

@pytest.mark.parametrize("run",("01","02"))
def test_v15_320bps_n0call73_guarded_rf_payload(run):
    archive=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator"
    iq=archive/f"tx16n-n0call73-320-run{run}.npy"
    if not iq.exists():pytest.skip("TX16N v15 RF capture not yet made")
    from k6_tx16n_polsrc_payload_analyze_v15 import analyze_file as analyze_v15
    result=analyze_v15(iq)
    frozen=json.loads((archive/f"tx16n-n0call73-320-run{run}-score-v15.json").read_text())
    assert frozen["iq_sha256"]==result["iq_sha256"]
    assert not frozen["qualification"]["qualified"] and not result["qualification"]["qualified"]
    assert result["score"]["payload_bits"]==64 and result["score"]["payload_bit_errors"]==5
    tx=json.loads((archive/f"tx16n-n0call73-320-run{run}.json").read_text())["hardware_lab_transaction"]
    assert tx["transmission_confirmed_by_firmware"]
    assert tx["original_module_restored"] and tx["original_radio_frequency_restored"]
    assert tx["new_test_code_sha256"]=="17f0bd1456a949ffdf1d74f3bafb7607f9b790f68e5667488eda99a9b26344a6"

@pytest.mark.parametrize(("run","errors"),(("01",17),("02",6)))
def test_v16_320bps_sync_marker_captures_remain_unqualified(run,errors):
    archive=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator"
    iq=archive/f"tx16n-n0call73-320-sync-run{run}.npy"
    if not iq.exists():pytest.skip("TX16N v16 RF capture not yet made")
    from k6_tx16n_polsrc_payload_analyze_v16 import analyze_file as analyze_v16
    result=analyze_v16(iq)
    frozen=json.loads((archive/f"tx16n-n0call73-320-sync-run{run}-score-v16.json").read_text())
    assert frozen["iq_sha256"]==result["iq_sha256"]
    assert not frozen["qualification"]["qualified"] and not result["qualification"]["qualified"]
    assert result["score"]["payload_bits"]==64 and result["score"]["payload_bit_errors"]==errors
    tx=json.loads((archive/f"tx16n-n0call73-320-sync-run{run}.json").read_text())["hardware_lab_transaction"]
    assert tx["transmission_confirmed_by_firmware"] and tx["module_completion"]["result"]==64
    assert tx["original_module_restored"] and tx["original_radio_frequency_restored"]
    assert tx["new_test_code_sha256"]=="3ca5c3174f28565ca4f894b85bea8dfe02c4dd66a30a9b64af701a08a2826033"

@pytest.mark.parametrize("run",("01","02"))
def test_v17_intermediate_rate_n0call73_guarded_rf_payload(run):
    archive=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator"
    iq=archive/f"tx16n-n0call73-315-run{run}.npy"
    if not iq.exists():pytest.skip("TX16N v17 RF capture not yet made")
    from k6_tx16n_polsrc_payload_analyze_v17 import analyze_file as analyze_v17
    result=analyze_v17(iq)
    frozen=json.loads((archive/f"tx16n-n0call73-315-run{run}-score-v17.json").read_text())
    assert frozen["iq_sha256"]==result["iq_sha256"]
    assert frozen["qualification"]["qualified"] and result["qualification"]["qualified"]
    assert result["score"]["decoded_ascii"]=="N0CALL73"
    assert result["score"]["payload_bits"]==64 and result["score"]["payload_bit_errors"]==0
    tx=json.loads((archive/f"tx16n-n0call73-315-run{run}.json").read_text())["hardware_lab_transaction"]
    assert tx["transmission_confirmed_by_firmware"] and tx["module_completion"]["result"]==64
    assert tx["original_module_restored"] and tx["original_radio_frequency_restored"]
    assert tx["new_test_code_sha256"]=="4102582653f5cddb4caf480a8cf0e7855744b379aee4d563df6bc9817b51b412"

@pytest.mark.parametrize(("run","errors"),(("01",15),("02",16)))
def test_v18_2945us_boundary_captures_remain_unqualified(run,errors):
    archive=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator"
    iq=archive/f"tx16n-n0call73-3155-run{run}.npy"
    if not iq.exists():pytest.skip("TX16N v18 RF capture not yet made")
    from k6_tx16n_polsrc_payload_analyze_v18 import analyze_file as analyze_v18
    result=analyze_v18(iq)
    frozen=json.loads((archive/f"tx16n-n0call73-3155-run{run}-score-v18.json").read_text())
    assert frozen["iq_sha256"]==result["iq_sha256"]
    assert not frozen["qualification"]["qualified"] and not result["qualification"]["qualified"]
    assert result["score"]["payload_bits"]==64 and result["score"]["payload_bit_errors"]==errors
    tx=json.loads((archive/f"tx16n-n0call73-3155-run{run}.json").read_text())["hardware_lab_transaction"]
    assert tx["transmission_confirmed_by_firmware"] and tx["module_completion"]["result"]==64
    assert tx["original_module_restored"] and tx["original_radio_frequency_restored"]
    assert tx["new_test_code_sha256"]=="5b43ba2eaa57d73c84b672e6ee3de24acaae2762e06f63a9fcf524f1c7d49a34"

@pytest.mark.parametrize(("run","errors"),(("01",4),("02",5)))
def test_v19_2960us_midpoint_captures_remain_unqualified(run,errors):
    archive=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator"
    iq=archive/f"tx16n-n0call73-316-run{run}.npy"
    if not iq.exists():pytest.skip("TX16N v19 RF capture not yet made")
    from k6_tx16n_polsrc_payload_analyze_v19 import analyze_file as analyze_v19
    result=analyze_v19(iq)
    frozen=json.loads((archive/f"tx16n-n0call73-316-run{run}-score-v19.json").read_text())
    assert frozen["iq_sha256"]==result["iq_sha256"]
    assert not frozen["qualification"]["qualified"] and not result["qualification"]["qualified"]
    assert result["score"]["payload_bits"]==64 and result["score"]["payload_bit_errors"]==errors
    tx=json.loads((archive/f"tx16n-n0call73-316-run{run}.json").read_text())["hardware_lab_transaction"]
    assert tx["transmission_confirmed_by_firmware"] and tx["module_completion"]["result"]==64
    assert tx["original_module_restored"] and tx["original_radio_frequency_restored"]
    assert tx["new_test_code_sha256"]=="2c5919d2250fed4a283118af6957903b308c3a1f007011e217ea8e6afcc97c1c"

@pytest.mark.parametrize(("run","errors"),(("01",0),("02",3)))
def test_v20_long_preamble_2960us_capture_results(run,errors):
    archive=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator"
    iq=archive/f"tx16n-n0call73-316-longpre-run{run}.npy"
    if not iq.exists():pytest.skip("TX16N v20 RF capture not yet made")
    from k6_tx16n_polsrc_payload_analyze_v20 import analyze_file as analyze_v20
    result=analyze_v20(iq)
    frozen=json.loads((archive/f"tx16n-n0call73-316-longpre-run{run}-score-v20.json").read_text())
    assert frozen["iq_sha256"]==result["iq_sha256"]
    assert result["score"]["payload_bits"]==64 and result["score"]["payload_bit_errors"]==errors
    assert result["qualification"]["qualified"]==(errors==0)
    tx=json.loads((archive/f"tx16n-n0call73-316-longpre-run{run}.json").read_text())["hardware_lab_transaction"]
    assert tx["transmission_confirmed_by_firmware"] and tx["module_completion"]["result"]==64
    assert tx["original_module_restored"] and tx["original_radio_frequency_restored"]
    assert tx["new_test_code_sha256"]=="3f81667204d6c904861b6e5e79fa44f3a0c10710824be854473f4185f7cb696c"

@pytest.mark.parametrize("run",("01","02"))
def test_v21_long_preamble_2965us_payload_passes(run):
    archive=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator"
    iq=archive/f"tx16n-n0call73-3165-longpre-run{run}.npy"
    if not iq.exists():pytest.skip("TX16N v21 RF capture not yet made")
    from k6_tx16n_polsrc_payload_analyze_v21 import analyze_file as analyze_v21
    result=analyze_v21(iq)
    frozen=json.loads((archive/f"tx16n-n0call73-3165-longpre-run{run}-score-v21.json").read_text())
    assert frozen["iq_sha256"]==result["iq_sha256"]
    assert frozen["qualification"]["qualified"] and result["qualification"]["qualified"]
    assert result["score"]["decoded_ascii"]=="N0CALL73"
    assert result["score"]["payload_bits"]==64 and result["score"]["payload_bit_errors"]==0
    tx=json.loads((archive/f"tx16n-n0call73-3165-longpre-run{run}.json").read_text())["hardware_lab_transaction"]
    assert tx["transmission_confirmed_by_firmware"] and tx["module_completion"]["result"]==64
    assert tx["original_module_restored"] and tx["original_radio_frequency_restored"]
    assert tx["new_test_code_sha256"]=="b7307d827e98f817b78d6d16c5a9a1497a5928172204e4b1ac94ebe35fd3aed9"

@pytest.mark.parametrize(("run","errors"),(("01",2),("02",0)))
def test_v22_long_preamble_2962us_capture_results(run,errors):
    archive=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator"
    iq=archive/f"tx16n-n0call73-3162-longpre-run{run}.npy"
    if not iq.exists():pytest.skip("TX16N v22 RF capture not yet made")
    from k6_tx16n_polsrc_payload_analyze_v22 import analyze_file as analyze_v22
    result=analyze_v22(iq)
    frozen=json.loads((archive/f"tx16n-n0call73-3162-longpre-run{run}-score-v22.json").read_text())
    assert frozen["iq_sha256"]==result["iq_sha256"]
    assert result["score"]["payload_bits"]==64 and result["score"]["payload_bit_errors"]==errors
    assert result["qualification"]["qualified"]==(errors==0)
    tx=json.loads((archive/f"tx16n-n0call73-3162-longpre-run{run}.json").read_text())["hardware_lab_transaction"]
    assert tx["transmission_confirmed_by_firmware"] and tx["module_completion"]["result"]==64
    assert tx["original_module_restored"] and tx["original_radio_frequency_restored"]
    assert tx["new_test_code_sha256"]=="21cdd3af670876c1baf80c3ad5be26d9211ebe4d15d2e08a6fee417515f05223"

@pytest.mark.parametrize(("run","errors"),(("01",3),("02",2)))
def test_v23_long_preamble_2964us_capture_results(run,errors):
    archive=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator"
    iq=archive/f"tx16n-n0call73-3164-longpre-run{run}.npy"
    if not iq.exists():pytest.skip("TX16N v23 RF capture not yet made")
    from k6_tx16n_polsrc_payload_analyze_v23 import analyze_file as analyze_v23
    result=analyze_v23(iq)
    frozen=json.loads((archive/f"tx16n-n0call73-3164-longpre-run{run}-score-v23.json").read_text())
    assert frozen["iq_sha256"]==result["iq_sha256"]
    assert result["score"]["payload_bits"]==64 and result["score"]["payload_bit_errors"]==errors
    assert result["qualification"]["qualified"] is False
    tx=json.loads((archive/f"tx16n-n0call73-3164-longpre-run{run}.json").read_text())["hardware_lab_transaction"]
    assert tx["transmission_confirmed_by_firmware"] and tx["module_completion"]["result"]==64
    assert tx["original_module_restored"] and tx["original_radio_frequency_restored"]
    assert tx["new_test_code_sha256"]=="b0159a0d6e5cb2899fa3688289ce6f3da7df7a70b697b2c6ea3db9e7a4747819"
