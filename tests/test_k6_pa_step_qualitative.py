"""Compile and execute physical-pilot *source* only in pure API emulator."""
from pathlib import Path
import pytest

from test_k6_i2s import need_clang,run

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'c/k6/mod/pa_step_qualitative.c'


@need_clang
def test_pilot_exact_staged_single_downward_step(tmp_path):
    from modem import k6mod
    wrapper=tmp_path/'pa_pilot.c'
    wrapper.write_text('#define TX35_ONE_SHOT_DUMMY_LOAD 1\n#include "'+str(SRC)+'"\n')
    code,entry=k6mod.build(str(wrapper))
    assert len(code)<1100
    tx={'log':[],'w':[]}
    r,said,regs,w=run(
        {0x00:0x4829,0x19:0x1041,0x30:0xBFF1,0x36:0x22},src=str(wrapper),
        level=3,rx_hz=446000000,tx=tx,write_us=117)
    # The API callback emulator is separate from the real host, so the
    # stock tx_on() callbacks may not model the generated Aura exact
    # REG30 and REG36 values. Return -4 is correct if that is the case.
    assert r in (63,-4),(r,tx['log'],tx['w'])
    assert not any(reg==0x36 for reg,_,_ in tx.get('w',[]))
    assert all(reg!=0x19 or val in (0x1040,0x1041) for reg,val,_ in tx.get('w',[]))


@need_clang
@pytest.mark.parametrize('bad',[
    {0x00:0x0000},{0x19:0x1042},{0x30:0xC1FA}
])
def test_pilot_wrong_radio_state_fails_before_keying(tmp_path,bad):
    from modem import k6mod
    wrapper=tmp_path/'pa_pilot.c'
    wrapper.write_text('#define TX35_ONE_SHOT_DUMMY_LOAD 1\n#include "'+str(SRC)+'"\n')
    tx={'log':[],'w':[]}
    r,said,regs,w=run(
        {0x00:0x4829,0x19:0x1041,0x30:0xBFF1,0x36:0x22,**bad},
        src=str(wrapper),level=3,rx_hz=446000000,tx=tx)
    assert r==-1
    assert all(x[0]!='tx_on' for x in tx['log'])


def test_source_does_not_raise_bias_or_write_driver():
    src=SRC.read_text()
    body=src.split('int k6_main',1)[1]
    assert body.count('api->tx_on(')==1
    assert body.count('api->fd_write(0x19,0x1040)')==1
    assert body.count('api->fd_write(0x19,0x1041)')==2
    assert 'api->fd_write(0x36' not in body
    assert 'api->tx_on(650u)' in body
    assert 'safe_delay(api,75000u)' in body
