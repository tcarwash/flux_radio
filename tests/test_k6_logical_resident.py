"""Exact-image persisted-ID SPI resident integration (entirely virtual)."""
import os
from pathlib import Path
import struct
import subprocess
import pytest
from test_k6_native_mode_identity import memory
from k6_resident_probe import build_probe
from k6_user_store_migrate import compact, BASE, END

def test_two_saved_modes_and_relocated_provider():
    image,elf=os.getenv('K6_SIM_LOGICAL_IMAGE'),os.getenv('K6_SIM_LOGICAL_ELF')
    if not image or not elf:
        pytest.skip('requires exact logical-resident firmware and ELF')
    u=pytest.importorskip('unicorn')
    from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2
    from sim.k6emu.__main__ import K6Board
    board=K6Board(Path(image),collect_mmio=False)
    board.flash_data[0xb000:0xb004]=b'AURA'
    records=memory(146520000,41)+memory(146550000,42)
    board.flash_data[:64]=records
    entries={2:build_probe(2,mode_id=41,label='MODE A'),
             7:build_probe(7,mode_id=42,label='MODE B')}
    def install():
        board.flash_data[BASE:END]=compact(entries)[0]
    install()
    row=next(r for r in subprocess.check_output(['llvm-nm','-S','-C',elf],text=True).splitlines()
             if r.endswith('aura::hal::arena::ARENA'))
    arena,arena_size=(int(v,16) for v in row.split()[:2])
    callback=arena+16+struct.unpack_from('<H',entries[2],24)[0]
    state=arena+((len(entries[2])+3)&~3)
    events=[]
    active=None
    def hook(uc,address,size,data):
        nonlocal active
        assert uc.reg_read(UC_ARM_REG_R0)==state
        mode=uc.mem_read(arena+21,1)[0]
        ev=uc.reg_read(UC_ARM_REG_R1)
        if ev==1:
            assert active is None
            active=mode
        else:
            assert active==mode
            if ev==4:active=None
        if ev==2:
            assert uc.reg_read(UC_ARM_REG_R2)=={41:146520000,42:146550000}[mode]
        events.append((mode,ev))
    board.uc.hook_add(u.UC_HOOK_CODE,hook,begin=callback,end=callback)
    def run(n=12_000_000):
        board.run(n)
        assert not board.fault,board.fault
    def key(name):
        board.press_key(name)
        run(8_000_000)
        board.press_key(name,False)
        run(12_000_000)
    run(70_000_000)
    assert not events
    key('VM')
    run()
    assert (41,1) in events and (41,2) in events,events[-20:]
    key('UP')
    run()
    assert (42,1) in events and (42,2) in events,events[-20:]
    assert (41,4) in events
    # Removal must stop this provider without falling back or altering records.
    del entries[7]
    install()
    run(24_000_000)
    assert active is None
    n=len(events)
    run()
    assert len(events)==n
    # Reinstall with the same logical identity at a different packed slot.
    entries[12]=build_probe(12,mode_id=42,label='MODE B')
    install()
    run(24_000_000)
    assert (42,1) in events[n:] and (42,2) in events[n:],events[n:]
    # A serial status request relinquishes the arena before dispatch, and
    # selection is still logical mode 42 afterwards.
    from test_k6_capability_sim import SimulatedSerial
    from k6_live import LiveLink
    import k6_live,k6_install
    from types import SimpleNamespace
    from unittest.mock import patch
    port=SimulatedSerial(board)
    clock=SimpleNamespace(monotonic=port.monotonic,sleep=port.sleep)
    n=len(events)
    with patch.object(k6_live,'time',clock),patch.object(k6_install,'time',clock):
        status=LiveLink(port,timeout=5,initial_seq=0).status()
    assert status['vfos'][status['master']]['mode_id']==42,status
    assert not status['transmitting']
    assert (42,4) in events[n:] or active is None
    assert bytes(board.flash_data[:64])==records
