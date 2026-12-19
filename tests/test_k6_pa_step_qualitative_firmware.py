"""Compiled actual installed-build firmware runs candidate pilot in virtual RAM/SPI.

No hardware or RF. Only tests the source code against the host module API.
"""
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_k6_capability_sim import simulated_radio
from k6_user_store_migrate import BASE,END,compact
from modem import k6mod
from k6_live import LiveLink
import k6_live

ROOT=Path(__file__).resolve().parents[1]

def test_actual_stock_host_holds_and_restores_reg19(simulated_radio,monkeypatch,tmp_path):
    source=ROOT/'c/k6/mod/pa_step_qualitative.c'
    image=os.environ.get('K6_SIM_STOCK_IMAGE')
    if not image:
        pytest.skip('set K6_SIM_STOCK_IMAGE to exact production firmware build')
    filename=tmp_path/'test_qualitative.c'
    filename.write_text('#define TX35_ONE_SHOT_DUMMY_LOAD 1\n#include "'+str(source)+'"\n')
    code,entry=k6mod.build(str(filename))
    envelope=k6mod.image(code,entry,222,None,level=3,lib=30)
    port=simulated_radio(Path(image).read_bytes(),cable_only=True)
    port.board.capture_tx_events=True
    monkeypatch.setattr(k6_live,'time',SimpleNamespace(monotonic=port.monotonic))
    port.board.flash_data[BASE:END]=compact({30:envelope})[0]
    link=LiveLink(port,timeout=5,initial_seq=0)
    assert link.tune(446000000)['standby_idle']
    port.board.fd_regs[0x00]=0x4829
    initial=dict(port.board.fd_regs)
    result=link.run_module(30,timeout=8,allow_higher_api=True)
    assert result['returned'],result
    print('TRACE_TX35',[(hex(r),hex(v)) for _,r,v in port.board.fd_write_events if r in (0x19,0x36,0x30)],flush=True)
    assert result['result']==63,(result,hex(port.board.fd_regs.get(0x36,0)),[(hex(r),hex(v)) for _,r,v in port.board.fd_write_events if r in (0x19,0x36,0x30)])
    writes=port.board.fd_write_events
    down=[t for t,r,v in writes if r==0x19 and v==0x1040]
    restores=[t for t,r,v in writes if r==0x19 and v==0x1041]
    assert len(down)==1 and len(restores)>=2,(down,restores)
    assert down[0]<restores[0]
    assert all(v in (0x1040,0x1041) for t,r,v in writes if r==0x19)
    assert not any(r==0x36 and (v&0x80) for t,r,v in writes if t>restores[-1])
    assert port.board.fd_regs[0x19]==0x1041
    assert port.board.fd_regs[0x36]&0x80==0
    final=link.status()
    assert final['standby_idle'] and not final['transmitting']
