from pathlib import Path
from types import SimpleNamespace
import os
import pytest
from test_k6_capability_sim import simulated_radio
from k6_user_store_migrate import compact,BASE,END
from modem import k6mod
from k6_live import LiveLink
import k6_live

def test_driver_only_no_external_pa_during_gain_changes(simulated_radio,monkeypatch):
    image=os.environ.get("K6_SIM_TX35_DRIVER_ONLY_IMAGE")
    if not image: pytest.skip("opt-in compiled bench image, virtual-only")
    root=Path(__file__).resolve().parents[1]
    port=simulated_radio(Path(image).read_bytes(),cable_only=True)
    port.board.capture_tx_events=True
    monkeypatch.setattr(k6_live,"time",SimpleNamespace(monotonic=port.monotonic))
    code,entry=k6mod.build(str(root/"c/k6/mod/tx35_driver_only_bench.c"))
    port.board.flash_data[BASE:END]=compact({30:k6mod.image(code,entry,225,None,level=3,lib=30)})[0]
    link=LiveLink(port,timeout=5,initial_seq=0)
    link.tune(446000000)
    port.board.fd_regs[0]=0x4829
    answer=link.run_module(30,timeout=8,allow_higher_api=True)
    assert answer["returned"] and answer["result"]==44,answer
    w=[(t,v) for t,r,v in port.board.fd_write_events if r==0x36]
    vals=[v for t,v in w]
    assert vals.count(0x001a)==4,vals
    assert all(vals[i+1]==0x0022 for i,v in enumerate(vals[:-1]) if v==0x001a),vals
    assert all(not(v&0x80) for v in vals[vals.index(0x001a):]),vals
    assert link.status()["standby_idle"] and not link.status()["transmitting"]
    assert port.board.fd_regs[0x36]==0x0022

def test_normal_firmware_keeps_driver_only_denied(simulated_radio,monkeypatch,tmp_path):
    image=os.environ.get("K6_SIM_TX35_DRIVER_DEFAULT_IMAGE")
    if not image: pytest.skip("requires normal compiled firmware")
    root=Path(__file__).resolve().parents[1]
    # Deliberately try the driver-only module against the normal image.
    port=simulated_radio(Path(image).read_bytes(),cable_only=True)
    port.board.capture_tx_events=True
    monkeypatch.setattr(k6_live,"time",SimpleNamespace(monotonic=port.monotonic))
    code,entry=k6mod.build(str(root/"c/k6/mod/tx35_driver_only_bench.c"))
    port.board.flash_data[BASE:END]=compact({30:k6mod.image(code,entry,223,None,level=3,lib=30)})[0]
    link=LiveLink(port,timeout=5,initial_seq=0)
    link.tune(446000000)
    port.board.fd_regs[0]=0x4829
    answer=link.run_module(30,timeout=8,allow_higher_api=True)
    assert answer["returned"] and answer["result"]==-9,answer
    assert not any(reg==0x36 and val==0x001a for _,reg,val in port.board.fd_write_events)
    assert link.status()["standby_idle"]
