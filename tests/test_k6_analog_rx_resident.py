"""Experimental AM/USB provider authorization against a compiled K6 image.

No real radio or SPI writes. RF chip register writes are emulator-only.
"""
import os
from pathlib import Path
import struct
import subprocess

import pytest

from test_k6_native_mode_identity import memory
from k6_resident_probe import build_probe
from k6_user_store_migrate import compact, BASE, END


def test_compiled_analog_rx_provider_handoffs():
    image = os.getenv('K6_SIM_ANALOG_IMAGE')
    elf = os.getenv('K6_SIM_ANALOG_ELF')
    if not image or not elf:
        pytest.skip('set K6_SIM_ANALOG_IMAGE and K6_SIM_ANALOG_ELF')
    u = pytest.importorskip('unicorn')
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1
    from sim.k6emu.__main__ import K6Board
    board = K6Board(Path(image), collect_mmio=False)
    board.flash_data[0xb000:0xb004] = b'AURA'
    # Synthetic wear-level settings slot: disable dual watch so the selected
    # channel remains the watched RF side throughout register assertions.
    # The actual radio, its calibration sector and user files are untouched.
    from k6_install import crc16_xmodem
    settings=bytearray(212)
    settings[0]=3  # squelch
    settings[1]=1  # tail elimination
    settings[5]=0  # dual standby OFF
    settings[7]=1  # VOX level
    settings[8]=8  # TOT
    settings[9]=1  # beeps
    settings[12]=2 # LCD contrast
    settings[17]=2 # backlight
    settings[18]=2 # channel display
    settings[19:25]=bytes((8,7,2,3,9,0)) # side key defaults
    off=0x9000+16+(212+2)
    board.flash_data[0x9000]=0xfe
    board.flash_data[off:off+212]=settings
    board.flash_data[off+212:off+214]=crc16_xmodem(settings).to_bytes(2,'little')
    records = memory(146_520_000, 1) + memory(146_550_000, 2)
    board.flash_data[:64] = records
    entries = {
        2: build_probe(2, mode_id=1, label='AM RX', rx_profile=1),
        7: build_probe(7, mode_id=2, label='USB RX', rx_profile=2),
    }
    def install():
        board.flash_data[BASE:END] = compact(entries)[0]
    install()
    row = next(r for r in subprocess.check_output(
        ['llvm-nm','-S','-C',elf],text=True).splitlines()
        if r.endswith('aura::hal::arena::ARENA'))
    arena, _ = (int(v,16) for v in row.split()[:2])
    callback = arena + 16 + struct.unpack_from('<H', entries[2],24)[0]
    events=[]
    active=None
    def hook(uc,address,size,data):
        nonlocal active
        assert uc.reg_read(UC_ARM_REG_R0)==arena+((len(entries[2])+3)&~3)
        mode=uc.mem_read(arena+21,1)[0]
        ev=uc.reg_read(UC_ARM_REG_R1)
        if ev==1:
            assert active is None, (active,events[-20:])
            active=mode
        else:
            assert active==mode,(active,mode,ev)
            if ev==4: active=None
        events.append((mode,ev))
    board.uc.hook_add(u.UC_HOOK_CODE,hook,begin=callback,end=callback)
    def run(n=16_000_000):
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
    assert (1,1) in events and (1,2) in events,events
    assert board.fd_regs.get(0x3d)==0x2aab,hex(board.fd_regs.get(0x3d,0))
    assert board.fd_regs.get(0x73,0)&0x10  # AFC disabled in AM
    # Both PTT and keyed TX paths must remain unavailable in receive-only
    # module modes, even while the host has selected physical AM reception.
    before=len(events)
    board.set_gpio('A',10,0)
    run(23_000_000)
    assert active==1
    board.set_gpio('A',10,1)
    run(10_000_000)
    assert (1,2) in events[before:]
    assert board.fd_regs.get(0x36)==0x22, "AM receive profile accidentally enabled PA"
    key('UP')
    run()
    assert (1,4) in events and (2,1) in events and (2,2) in events,events[-20:]
    assert board.fd_regs.get(0x3d)==0,board.fd_regs.get(0x3d)
    assert board.fd_regs.get(0x73,0)&0x10  # AFC disabled in USB
    board.set_gpio('A',10,0)
    run(20_000_000)
    assert board.fd_regs.get(0x36)==0x22, "USB RX-only provider keyed PA"
    board.set_gpio('A',10,1)
    run(8_000_000)
    # Removing the USB provider mutes RX instead of silently falling back to FM.
    del entries[7]
    install()
    run(27_000_000)
    assert active is None,events[-15:]
    assert board.fd_regs.get(0x3d)==0x2aab,board.fd_regs
    n=len(events)
    run()
    assert len(events)==n
    entries[12]=build_probe(12,mode_id=2,label='USB RX',rx_profile=2)
    install()
    run(25_000_000)
    assert (2,1) in events[n:] and board.fd_regs.get(0x3d)==0
    # A host request must stop arena code and restore the unavailable
    # physical profile before running the serial callback stack.
    from test_k6_capability_sim import SimulatedSerial
    from k6_live import LiveLink
    import k6_install,k6_live
    from types import SimpleNamespace
    from unittest.mock import patch
    port=SimulatedSerial(board)
    clock=SimpleNamespace(monotonic=port.monotonic,sleep=port.sleep)
    n=len(events)
    with patch.object(k6_live,'time',clock),patch.object(k6_install,'time',clock):
        status=LiveLink(port,timeout=5,initial_seq=0).status()
    assert status['vfos'][status['master']]['mode']=='USB',status
    assert not status['transmitting']
    assert (2,4) in events[n:]
    assert board.fd_regs.get(0x3d)==0x2aab
    assert bytes(board.flash_data[:64])==records
