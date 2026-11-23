"""TX16E v2 B-chip DCS code/polarity module and RF Golay-stream scorer.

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

SOURCE=ROOT/"c/k6/mod/tx16e_dcs_codeword_v2.c"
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
    assert [v for reg,v,t in tx["w"] if reg==0x07]==[0x0ad7]
    # REG07 is banked/write-only on the real B-chip. TXOFF + core
    # RX reinitialization reclaims it; the emulator does not model that.
    assert after[0x07]==0x0ad7
    assert all(reg not in (0x30,0x33,0x36,0x37,0x38,0x39,0x40,
                           0x5f) for reg,v,t in tx["w"])
    for reg in (0x51,0x52,0x70,0x71):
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




def test_v2_does_not_assume_scalar_readback_for_banked_DCS_registers():
    source=SOURCE.read_text()
    assert "put_verify(api,REG_CT_FREQ" not in source
    assert "api->fd_read(REG_CT_FREQ)" not in source
    assert "api->fd_read(REG_DCS_DATA)" not in source
    assert "api->fd_write(REG_CT_FREQ,DCS_BAUD_WORD)" in source
    assert "put_verify(api,REG_CT_CTRL,STEPS[i].control)" in source
    assert "api->tx_off()" in source
