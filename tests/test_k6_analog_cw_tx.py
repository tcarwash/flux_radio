"""Compiled K6 provider-gated *keyed* CW TX, virtual RF registers only.

Real radio, SDR and SPI are untouched. Verify both TX permission and revocation.
"""
import os
import struct
import subprocess
from pathlib import Path

import pytest

from test_k6_native_mode_identity import memory
from k6_resident_probe import build_probe
from k6_user_store_migrate import BASE, END, compact


def test_provider_cw_keying_and_revocation():
    image=os.getenv('K6_SIM_CW_TX_IMAGE')
    elf=os.getenv('K6_SIM_CW_TX_ELF')
    if not image or not elf:
        pytest.skip('requires opt-in compiled analog CW TX image and matching ELF')
    u=pytest.importorskip('unicorn')
    from unicorn.arm_const import UC_ARM_REG_R1
    from sim.k6emu.__main__ import K6Board
    from k6_install import crc16_xmodem

    board=K6Board(Path(image),collect_mmio=False,capture_tx_events=True)
    board.flash_data[0xb000:0xb004]=b'AURA'
    settings=bytearray(212)
    settings[0]=3   # squelch
    settings[1]=1   # tail elimination
    settings[5]=0   # single watch
    settings[7]=1
    settings[8]=8   # TOT
    settings[9]=1
    settings[12]=2
    settings[17]=2
    settings[18]=2
    settings[19:25]=bytes((8,7,2,3,9,0))
    settings[162]=1 # CW semi-BK-IN; the absent-provider case must still deny
    off=0x9000+16+(212+2)
    board.flash_data[0x9000]=0xfe
    board.flash_data[off:off+212]=settings
    board.flash_data[off+212:off+214]=crc16_xmodem(settings).to_bytes(2,'little')
    channels=memory(145_500_000,3)+memory(145_525_000,2)
    board.flash_data[:64]=channels

    entries={}
    def install():
        board.flash_data[BASE:END]=compact(entries)[0]
    install()

    row=next(r for r in subprocess.check_output(
        ['llvm-nm','-S','-C',elf],text=True).splitlines()
        if r.endswith('aura::hal::arena::ARENA'))
    arena=int(row.split()[0],16)
    arena_bytes=int(row.split()[1],16)
    probe=build_probe(2,mode_id=3,rx_profile=3,label='CW RX')
    callback=arena+16+struct.unpack_from('<H',probe,24)[0]
    events=[]
    def hook(uc,address,size,data):
        events.append(uc.reg_read(UC_ARM_REG_R1))
    board.uc.hook_add(u.UC_HOOK_CODE,hook,begin=callback,end=callback)
    def run(n=15_000_000):
        board.run(n)
        assert not board.fault,board.fault
    def key(name):
        board.press_key(name);run(8_000_000)
        board.press_key(name,False);run(12_000_000)
    def ptt(down):
        board.set_gpio('A',10,0 if down else 1)
        run(18_000_000)
    def pa():return board.fd_regs.get(0x36)
    def tx_writes():
        return [(t,r,v) for t,r,v in board.fd_write_events if r==0x36 and v!=0x22]

    run(70_000_000)
    key('VM')
    run()
    assert not events
    before=len(tx_writes())
    ptt(True)
    assert len(tx_writes())==before, 'missing CW provider keyed PA'
    ptt(False)

    # A v2 CW receive provider may run, but cannot grant TX.
    entries[2]=probe
    install()
    run(25_000_000)
    assert 1 in events and 2 in events,events[-15:]
    before=len(tx_writes())
    ptt(True)
    assert len(tx_writes())==before,'RX-only CW provider keyed PA'
    ptt(False)
    del entries[2];install();run(25_000_000)
    assert 4 in events
    # v3 explicitly requests the gated keyed-CW native TX service.
    entries[7]=build_probe(7,mode_id=3,rx_profile=3,tx_profile=3,label='CW RXTX')
    install();run(25_000_000)
    before=len(tx_writes())
    ptt(True)
    assert len(tx_writes())>before,'authorized CW PTT failed to key native PA'
    assert pa()!=0x22,('CW PA not enabled',hex(pa() or 0))
    # Already-running CW must not re-enter the SPI callback.
    n=len(events)
    run(5_000_000)
    assert len(events)==n,'resident callback executed during CW key'
    ptt(False)
    assert pa()==0x22,'CW key release left PA enabled'
    run(60_000_000)
    assert board.fd_regs.get(0x30)!=0xC1FE,'CW hang left TX on'
    # Keys may rekey without a SPI reload on each dot/dash.
    n=events.count(1)
    ptt(True)
    assert pa()!=0x22
    assert events.count(1)==n
    # Removal while carrier is keyed: must actively revoke and unkey.
    del entries[7]
    install()
    run(25_000_000)
    assert pa()==0x22, 'removed provider left PA on'
    assert 4 in events
    before=len(tx_writes())
    run(12_000_000)
    assert len(tx_writes())==before,'keyed radio after provider removal'
    # Reinstallation while the original PTT is STILL HELD must not re-key.
    # The user must physically release before they can start a new TX.
    entries[12]=build_probe(12,mode_id=3,rx_profile=3,tx_profile=3,label='CW RXTX')
    install()
    run(30_000_000)
    assert events.count(1)>n,events[-25:]
    assert pa()==0x22,'reinstall while PTT held unexpectedly transmitted'
    before=len(tx_writes())
    run(15_000_000)
    assert len(tx_writes())==before,'rearmed before physical PTT release'
    ptt(False)
    before=len(tx_writes())
    ptt(True)
    assert len(tx_writes())>before and pa()!=0x22
    ptt(False)
    assert pa()==0x22
    # Corrupt the runtime's upper arena guard during another physical key.
    # It must fail closed and drop PA even though STOP can no longer call
    # the damaged resident code. This uses Unicorn memory, never real RAM.
    ptt(True)
    assert pa()!=0x22
    guard=arena+arena_bytes-4096-4
    board.uc.mem_write(guard,b"\x00"*4)
    run(18_000_000)
    assert pa()==0x22,"arena guard corruption left CW PA on"
    ptt(False)
    assert bytes(board.flash_data[:64])==channels
    board.close_rf()
