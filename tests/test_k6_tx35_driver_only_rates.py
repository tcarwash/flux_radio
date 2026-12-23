from pathlib import Path
from types import SimpleNamespace
import os,pytest
from test_k6_capability_sim import simulated_radio
from k6_user_store_migrate import compact,BASE,END
from modem import k6mod
from k6_live import LiveLink
import k6_live

def test_driver_only_rates_physical_source_on_virtual_firmware(simulated_radio,monkeypatch):
    image=os.environ.get('K6_SIM_TX35_DRIVER_ONLY_IMAGE')
    if not image:pytest.skip('opt-in compiled bench firmware required')
    root=Path(__file__).resolve().parents[1]
    port=simulated_radio(Path(image).read_bytes(),cable_only=True)
    port.board.capture_tx_events=True
    monkeypatch.setattr(k6_live,'time',SimpleNamespace(monotonic=port.monotonic))
    code,entry=k6mod.build(str(root/'c/k6/mod/tx35_driver_only_rates_bench.c'))
    port.board.flash_data[BASE:END]=compact({30:k6mod.image(code,entry,225,None,level=3,lib=30)})[0]
    link=LiveLink(port,timeout=5,initial_seq=0)
    link.tune(446000000);port.board.fd_regs[0]=0x4829
    ans=link.run_module(30,timeout=8,allow_higher_api=True)
    assert ans['returned'] and ans['result']==72,ans
    w=[(t,v) for t,r,v in port.board.fd_write_events if r==0x36]
    assert sum(v==0x001a for t,v in w)==36,w
    driver_start=next(i for i,(t,v) in enumerate(w) if v==0x001a)
    assert all(not(v&0x80) for t,v in w[driver_start:]),w
    for i,(t,v) in enumerate(w[:-1]):
        if v==0x001a: assert w[i+1][1]==0x0022,w
    assert link.status()['standby_idle'] and not link.status()['transmitting']
    assert port.board.fd_regs[0x36]==0x0022
