"""Run a deliberately unsafe module only in the compiled-firmware emulator."""
from pathlib import Path
from types import SimpleNamespace
import os

import pytest

from test_k6_capability_sim import simulated_radio
from modem import k6mod
from k6_user_store_migrate import compact,BASE,END
from k6_live import LiveLink
import k6_live

ROOT=Path(__file__).resolve().parents[1]
GUEST=ROOT/'tests/fixtures/k6_pa_bias_bench_sim.c'


def test_compiled_host_bias_guard_and_end_of_tx_restore(simulated_radio,monkeypatch):
    image=os.environ.get('K6_SIM_PA_GUARD_IMAGE')
    if not image:
        pytest.skip('needs opt-in K6_PA_BIAS_BENCH compiled lab image')
    port=simulated_radio(Path(image).read_bytes(),cable_only=True)
    port.board.capture_tx_events=True
    monkeypatch.setattr(k6_live,'time',SimpleNamespace(monotonic=port.monotonic))
    code,entry=k6mod.build(str(GUEST))
    # Tests use a virtual SPI copy; do NOT mutate a radio or real SPI.
    env=k6mod.image(code,entry,126,None,level=3,lib=30)
    port.board.flash_data[BASE:END]=compact({30:env})[0]
    link=LiveLink(port,timeout=5,initial_seq=0)
    start=link.tune(446000000)
    assert start['standby_idle'] and start['vfos'][0]['hz']==446000000
    # The generic K6Board model defaults CHIPID reads to zero; this test
    # uses a separately declared virtual FD6818B identity (not real RF).
    port.board.fd_regs[0x00]=0x4829
    original_reg19=port.board.fd_regs.get(0x19)
    assert original_reg19==0x1041,original_reg19
    answer=link.run_module(30,timeout=8,allow_higher_api=True)
    assert answer['returned'] and answer['result']==77,answer
    assert answer['reports']==['pa bias guarded: 1041->1040->restore'],answer
    changes=[(t,val) for t,reg,val in port.board.fd_write_events if reg==0x19]
    assert any(val==0x1040 for _,val in changes),changes
    assert changes[-1][1]==0x1041,changes
    assert all(val in (0x1040,0x1041) for _,val in changes)
    assert port.board.fd_regs[0x19]==0x1041
    assert port.board.fd_regs[0x36]&0x80==0
    end=link.status()
    assert end['standby_idle'] and not end['transmitting']
    assert all(k.startswith(k6_live.MAGIC) for k in port.requests)


def test_ordinary_firmware_denies_all_module_reg19_writes(simulated_radio,monkeypatch):
    image=os.environ.get('K6_SIM_PA_DEFAULT_IMAGE')
    if not image:
        pytest.skip('requires default non-bench compiled firmware')
    port=simulated_radio(Path(image).read_bytes(),cable_only=True)
    port.board.capture_tx_events=True
    monkeypatch.setattr(k6_live,'time',SimpleNamespace(monotonic=port.monotonic))
    code,entry=k6mod.build(str(GUEST))
    envelope=k6mod.image(code,entry,222,None,level=3,lib=30)
    port.board.flash_data[BASE:END]=compact({30:envelope})[0]
    link=LiveLink(port,timeout=5,initial_seq=0)
    link.tune(446000000)
    port.board.fd_regs[0x00]=0x4829
    answer=link.run_module(30,timeout=8,allow_higher_api=True)
    # The fixture rejects if RX write is allowed or TX write works.
    # Under default guard it reaches -10: even a downward value is denied.
    assert answer['returned'] and answer['result']==-10,answer
    assert not any(reg==0x19 for _,reg,_ in port.board.fd_write_events)
    assert port.board.fd_regs[0x19]==0x1041
    status=link.status()
    assert status['standby_idle'] and not status['transmitting']


def test_host_forces_pa_off_bias_restore_on_module_return(simulated_radio,monkeypatch):
    image=os.environ.get('K6_SIM_PA_GUARD_IMAGE')
    if not image:
        pytest.skip('needs opt-in K6_PA_BIAS_BENCH compiled lab image')
    guest=ROOT/'tests/fixtures/k6_pa_bias_auto_restore_sim.c'
    code,entry=k6mod.build(str(guest))
    env=k6mod.image(code,entry,223,None,level=3,lib=30)
    port=simulated_radio(Path(image).read_bytes(),cable_only=True)
    port.board.capture_tx_events=True
    monkeypatch.setattr(k6_live,'time',SimpleNamespace(monotonic=port.monotonic))
    port.board.flash_data[BASE:END]=compact({30:env})[0]
    link=LiveLink(port,timeout=5,initial_seq=0)
    link.tune(446000000)
    port.board.fd_regs[0x00]=0x4829
    result=link.run_module(30,timeout=8,allow_higher_api=True)
    assert result['returned'] and result['result']==91,result
    vals=[v for _,r,v in port.board.fd_write_events if r==0x19]
    assert vals==[0x1040,0x1041],vals
    # Host explicitly dropped PA before restoring initial bias.
    seq=[(r,v) for _,r,v in port.board.fd_write_events if r in (0x19,0x36)]
    restore_index=seq.index((0x19,0x1041))
    assert any(r==0x36 and not (v&0x80) for r,v in seq[:restore_index]),seq
    assert port.board.fd_regs[0x19]==0x1041
    assert link.status()['standby_idle'] and not link.status()['transmitting']


def test_bench_module_outside_slot30_cannot_modify_bias(simulated_radio,monkeypatch):
    image=os.environ.get('K6_SIM_PA_GUARD_IMAGE')
    if not image:
        pytest.skip('needs opt-in K6_PA_BIAS_BENCH compiled lab image')
    guest=ROOT/'tests/fixtures/k6_pa_bias_auto_restore_sim.c'
    code,entry=k6mod.build(str(guest))
    env=k6mod.image(code,entry,224,None,level=3,lib=24)
    port=simulated_radio(Path(image).read_bytes(),cable_only=True)
    port.board.capture_tx_events=True
    monkeypatch.setattr(k6_live,'time',SimpleNamespace(monotonic=port.monotonic))
    port.board.flash_data[BASE:END]=compact({24:env})[0]
    link=LiveLink(port,timeout=5,initial_seq=0)
    link.tune(446000000)
    port.board.fd_regs[0x00]=0x4829
    result=link.run_module(24,timeout=8,allow_higher_api=True)
    assert result['returned'] and result['result']==-5,result
    assert not any(reg==0x19 for _,reg,_ in port.board.fd_write_events)
    assert port.board.fd_regs[0x19]==0x1041
    assert link.status()['standby_idle']


def test_virtual_on_air_bias_step_has_bounded_carrier_on_and_exact_order(simulated_radio,monkeypatch,tmp_path):
    """Simulate source timing and PA register writes; NEVER emits physical RF."""
    image=os.environ.get('K6_SIM_PA_GUARD_IMAGE')
    if not image:
        pytest.skip('requires opt-in K6_PA_BIAS_BENCH compiled lab image')
    fixture=ROOT/'tests/fixtures/k6_tx35_step_emulator.c'
    wrapped=tmp_path/'virtual_tx35.c'
    wrapped.write_text('#define TX35_VIRTUAL_BOARD_ONLY 1\n#include "'+str(fixture)+'"\n')
    code,entry=k6mod.build(str(wrapped))
    env=k6mod.image(code,entry,225,None,level=3,lib=30)
    port=simulated_radio(Path(image).read_bytes(),cable_only=True)
    port.board.capture_tx_events=True
    monkeypatch.setattr(k6_live,'time',SimpleNamespace(monotonic=port.monotonic))
    port.board.flash_data[BASE:END]=compact({30:env})[0]
    link=LiveLink(port,timeout=5,initial_seq=0)
    assert link.tune(446000000)['standby_idle']
    port.board.fd_regs[0x00]=0x4829
    answer=link.run_module(30,timeout=8,allow_higher_api=True)
    assert answer['returned'] and answer['result']==63,answer
    trace=port.board.fd_write_events
    down=[t for t,r,v in trace if r==0x19 and v==0x1040]
    restore=[t for t,r,v in trace if r==0x19 and v==0x1041]
    # Module explicitly restores while keyed; host independently
    # reasserts the full baseline with PA off at the end.
    assert len(down)==1 and len(restore)==2,(down,restore)
    assert down[0]<restore[0]<restore[1]
    assert .065<(restore[0]-down[0])/96_000_000<.095
    # REG36 PA on (bit7), distinct from TX chip state, brackets both
    # register requests. No abnormal 0x19 writes are permitted.
    pa_on=[t for t,r,v in trace if r==0x36 and (v&0x80)]
    assert pa_on and max(pa_on)<down[0]
    assert all(v in (0x1040,0x1041) for _,r,v in trace if r==0x19)
    assert port.board.fd_regs[0x19]==0x1041
    assert port.board.fd_regs[0x36]&0x80==0
    assert link.status()['standby_idle']
