"""Physical RX-only register baseline module: emulator negative and safety tests."""
from pathlib import Path
import re

import pytest

from test_k6_i2s import need_clang, run

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'c/k6/mod/pa_preflight_regs.c'

@need_clang
def test_pa_census_is_rx_only_and_reports_full_register_words():
    src=SRC.read_text()
    # Ignore comments, which explain the intentional absence of these calls.
    body=src[src.index('int k6_main('):]
    for f in ('fd_write(', 'tx_on(', 'tx_pa(', 'tx_off(', 'tune(',
              'cal_write(', 'fl_prog(', 'fl_erase('):
        assert f not in body
    regs={0x00:0x4829,0x19:0x1041,0x30:0xbff1,0x36:0x0022,0x37:0x0000}
    ret,lines,after,writes=run(regs,src=str(SRC),level=2,rx_hz=446000000)
    assert ret==35,(ret,lines)
    assert lines==[
       'TX35 RX-only chip=4829 REG19=1041 REG30=BFF1',
       'TX35 RX-only REG36=0022 REG37=0000'
    ]
    assert all(after[k]==v for k,v in regs.items())
    assert writes==[]

@need_clang
@pytest.mark.parametrize('rx,changed,expected',[
    (443500000,{},-2),
    (446000000,{0x30:0xc1fe},-3),
    (446000000,{0x00:0x4819},-5),
])
def test_pa_census_fail_closed(rx,changed,expected):
    regs={0x00:0x4829,0x19:0x1041,0x30:0xbff1,0x36:0x22,0x37:0}
    ret,lines,_,writes=run({**regs,**changed},src=str(SRC),level=2,rx_hz=rx)
    assert ret==expected
    assert not writes
    if expected in (-2,-3):assert not lines
