from pathlib import Path
from types import SimpleNamespace
import os
import pytest
from test_k6_capability_sim import simulated_radio
from k6_user_store_migrate import compact,BASE,END
from modem import k6mod
from k6_live import LiveLink
import k6_live

def test_driver_pulses_virtual_emulator(simulated_radio,monkeypatch):
    image=os.environ.get('K6_SIM_TX35_DRIVER_IMAGE')
    if not image:pytest.skip('requires compiled bench firmware; virtual-only')
    root=Path(__file__).resolve().parents[1]
    port=simulated_radio(Path(image).read_bytes(),cable_only=True)
    port.board.capture_tx_events=True
    monkeypatch.setattr(k6_live,'time',SimpleNamespace(monotonic=port.monotonic))
    code,entry=k6mod.build(str(root/'c/k6/mod/tx35_driver_pulses_bench.c'))
    port.board.flash_data[BASE:END]=compact({30:k6mod.image(code,entry,225,None,level=3,lib=30)})[0]
    l=LiveLink(port,timeout=5,initial_seq=0)
    l.tune(446000000);port.board.fd_regs[0]=0x4829
    ans=l.run_module(30,timeout=8,allow_higher_api=True)
    assert ans['returned'] and ans['result']==36,ans
    assert 'driver pulses 5/2/1 ms done' in ans['reports'],ans
    writes=[(t,v) for t,reg,v in port.board.fd_write_events if reg==0x36]
    seq=[(t,v) for t,v in writes if (v&255) in (0xa2,0x9a)]
    orig=seq[0][1]
    assert len(seq)>=73, (len(seq),seq[:12])
    # Any post-baseline radio-on word is either the lower driver gain or
    # exact original restore. Exactly 36 downward pulses, all restored.
    driver=[v for _,v in seq if (v&255)==0x9a]
    assert len(driver)==36,len(driver)
    for v in driver:assert v>>8==orig>>8
    assert all((v>>8)==(orig>>8) for _,v in seq)
    assert l.status()['standby_idle'] and not l.status()['transmitting']
    assert port.board.fd_regs[0x36]&0x80==0
