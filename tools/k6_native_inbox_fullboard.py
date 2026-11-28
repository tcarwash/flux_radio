#!/usr/bin/env python3
"""Real linked Cortex-M0 native Inbox: MENU/Down/ACK/#/EXIT key path.

Only a virtual K6Board and RAM0 notification queue; no physical radio,
serial connection, RF, KUL2 writes, or user SPI reads.
"""
from __future__ import annotations
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tools')]
from k6_user_store_migrate import compact,BASE,END
from k6_shared_api27_link_gate import verify

def exercise(image:Path,elf:Path):
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1
    from sim.k6emu.__main__ import K6Board
    gate=verify(elf,image)
    if not gate['allowed']:raise RuntimeError('bad link gate')
    sym={}
    for row in subprocess.check_output(['llvm-nm','-S',str(elf)],text=True).splitlines():
        parts=row.split()
        if len(parts)==4:sym[parts[-1]]=(int(parts[0],16),int(parts[1],16))
    assert sym['K6_SHARED_RESIDENT'][1]==976
    ram=sym['K6_SHARED_RESIDENT'][0]+708
    for name in ('k6_inbox_copy','k6_inbox_local_action','k6_inbox_status'):
        if name not in sym:raise RuntimeError(name+' not linked')
    with tempfile.TemporaryDirectory(prefix='flux-native-inbox-') as d:
        file=Path(d)/'spi.bin'
        image_from_elf=Path(d)/'from_elf.bin'
        subprocess.run(['llvm-objcopy','-O','binary',str(elf),str(image_from_elf)],check=True)
        if image_from_elf.read_bytes()!=image.read_bytes():
            raise RuntimeError('ELF/binary mismatch')
        spi=bytearray(b'\xff'*(2*1024*1024))
        spi[0xb000:0xb004]=b'AURA'
        spi[BASE:END]=compact({})[0]
        file.write_bytes(spi)
        with open(os.devnull,'w') as sink,contextlib.redirect_stdout(sink):
            board=K6Board(image,spi_image=file,
                          adc_inputs={0:0,1:0},collect_mmio=False)
            calls={'copy':0,'status':0,'local':[]}
            def on_copy(uc,addr,size,_):calls['copy']+=1
            def on_status(uc,addr,size,_):calls['status']+=1
            def on_local(uc,addr,size,_):
                calls['local'].append([uc.reg_read(UC_ARM_REG_R0),uc.reg_read(UC_ARM_REG_R1)])
            for name,fn in (('k6_inbox_copy',on_copy),('k6_inbox_status',on_status),
                            ('k6_inbox_local_action',on_local)):
                addr=sym[name][0]&~1
                board.uc.hook_add(UC_HOOK_CODE,fn,begin=addr,end=addr)
            def run(cycles):
                board.run(cycles,2048)
                if board.fault or board.powered_off:
                    raise RuntimeError(f'CPU fault/off: {board.fault}')
            def state():
                b=board.uc.mem_read(ram+12,2)
                return list(b)
            def key(k):
                board.press_key(k,True);run(3_000_000)
                board.press_key(k,False);run(6_000_000)
            for _ in range(18):run(12_000_000)
            initial=state()
            if initial!=[1,1]:raise RuntimeError(f'no trusted low-battery message: {initial}')
            if calls['copy']:raise RuntimeError('notice copied while still at standby')
            key('MENU')  # standby -> app menu
            key('DOWN')  # SETTINGS -> CHANNELS
            key('DOWN')  # CHANNELS -> INBOX
            key('MENU')  # enter native Inbox
            opened=state()
            copied=calls['copy']
            if copied<1 or opened!=[1,1]:
                raise RuntimeError(f'inbox not rendered or auto-ACK: {copied} {opened}')
            key('MENU')  # ACK, local confirmed
            ack=state()
            if ack!=[1,0]:raise RuntimeError(f'ACK did not change the resident count: {ack}')
            key('#') # dismiss already-ACKed
            dismissed=state()
            if dismissed!=[0,0]:raise RuntimeError(f'dismiss did not remove message: {dismissed}')
            if len(calls['local'])!=2:
                raise RuntimeError(f'unexpected local actions {calls["local"]!r}')
            key('EXIT')
            key('EXIT') # app menu -> standby
            end=state()
            if end!=[0,0]:raise RuntimeError('unread unexpectedly restored')
            if spi!=board.flash_data:
                raise RuntimeError('virtual SPI changed by inbox')
            return {
                'passed':True,'gate':gate,'initial':initial,'opened':opened,
                'ack':ack,'dismissed':dismissed,'returned':end,'calls':calls,
                'no_automatic_ack':True,'no_spi_mutations':True,
                'no_real_RF_or_PTT':True,'no_physical_hardware':True,
                'image_sha256':hashlib.sha256(image.read_bytes()).hexdigest(),
                'virtual_ms':round(board.cycles/96_000,1)
            }

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('image',type=Path)
    p.add_argument('elf',type=Path)
    a=p.parse_args()
    print(json.dumps(exercise(a.image,a.elf),indent=2))
