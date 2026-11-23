"""PA-off DCS register readback diagnostic: distinguish write acceptance
from scalar readback of banked and double-halfword RFIC registers.
"""
from pathlib import Path
import sys
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from modem import k6mod
from test_k6_i2s import run,need_clang

SOURCE=ROOT/"c/k6/mod/tx16e_dcs_diag.c"
INIT={0:0x4829,0x07:0x61ce,0x08:0x8000,0x51:0,
      0x67:0x0080}


def wrapper(tmp_path,*,ack_fixture=True,ack_watchdog=True):
    w=tmp_path/"tx16e-dcs-readback-paoff.c"
    w.write_text(
        "#define DCS_DIAG_BENCH_ENABLE 1\n"
        f"#define DCS_DIAG_FIXTURE_ACK {int(ack_fixture)}\n"
        f"#define DCS_DIAG_WATCHDOG_ACK {int(ack_watchdog)}\n"
        f'#include "{SOURCE}"\n'
    )
    return w


@need_clang
def test_DCS_PA_off_diagnostic_exact_writes_and_report(tmp_path):
    w=wrapper(tmp_path)
    code,entry=k6mod.build(str(w))
    assert entry==0 and len(code)<4096
    tx={}
    ret,said,after,writes=run(dict(INIT),src=str(w),level=3,
                               rx_hz=433500000,tx=tx,write_us=150)
    assert ret==6,said
    assert tx["log"][0][:2]==("tx_on",600)
    assert tx["log"][-1][0]=="tx_off"
    assert [x[1] for x in tx["log"] if x[0]=="tx_pa"]==[0,0]
    assert [(r,v) for r,v,t in tx["w"]]==[
        (0x07,0x0ad7),(0x08,0x0813),(0x08,0x8763),
        (0x51,0x8032),(0x51,0),(0x07,0x61ce)
    ]
    assert said[-1].startswith("r07=0ad7 r51=8032 r08=8763 w=1111")
    assert after[0x07]==INIT[0x07] and after[0x51]==0


@need_clang
@pytest.mark.parametrize("fixture,watchdog",[(False,True),(True,False)])
def test_DIAG_compiler_requires_two_acks(tmp_path,fixture,watchdog):
    with pytest.raises(Exception):
        k6mod.build(str(wrapper(tmp_path,ack_fixture=fixture,
                                     ack_watchdog=watchdog)))


@need_clang
def test_inert_source_never_keys_TX():
    tx={}
    ret,said,after,writes=run(dict(INIT),src=str(SOURCE),level=3,
                               rx_hz=433500000,tx=tx)
    assert ret==-9 and not tx.get("log")


def test_diagnostic_does_not_have_RF_PA_enable():
    content=SOURCE.read_text()
    assert "api->tx_pa(1)" not in content
    assert "api->tx_on(600u)" in content
    assert "api->tx_pa(0)" in content
    assert "mod_fd_write" not in content
