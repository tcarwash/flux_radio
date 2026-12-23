from pathlib import Path
import pytest
from types import SimpleNamespace
import os
from test_k6_capability_sim import simulated_radio
from k6_user_store_migrate import compact,BASE,END
from modem import k6mod
from k6_live import LiveLink
import k6_live
def test_driver_step(simulated_radio,monkeypatch):
    folder=Path.home()/'flux-bench/tx35-driver-20261201'
    image=os.environ.get('K6_SIM_TX35_DRIVER_IMAGE')
    if not image: pytest.skip('Requires opt-in compiled bench image; never runs physical RF')
    port=simulated_radio(Path(image).read_bytes(),cable_only=True)
    port.board.capture_tx_events=True
    monkeypatch.setattr(k6_live,'time',SimpleNamespace(monotonic=port.monotonic))
    c,e=k6mod.build(str(Path(__file__).resolve().parents[1]/'c/k6/mod/tx35_driver_step_bench.c'))
    port.board.flash_data[BASE:END]=compact({30:k6mod.image(c,e,225,None,level=3,lib=30)})[0]
    l=LiveLink(port,timeout=5,initial_seq=0)
    l.tune(446000000)
    port.board.fd_regs[0]=0x4829
    ans=l.run_module(30,timeout=8,allow_higher_api=True)
    print(ans)
    assert ans['returned'] and ans['result']==63
    writes=[(t,v) for t,r,v in port.board.fd_write_events if r==0x36]
    print('PA TRACE',writes)
    i=next(i for i,(_,v) in enumerate(writes) if v&255==0x9a)
    assert writes[i-1][1]&255==0xa2 and writes[i+1][1]==writes[i-1][1]
    assert writes[i][1]&0xff00==writes[i-1][1]&0xff00
    assert l.status()['standby_idle'] and not l.status()['transmitting']
    assert port.board.fd_regs[0x36]&0x80==0
