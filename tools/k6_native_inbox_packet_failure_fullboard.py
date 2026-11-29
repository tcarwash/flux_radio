#!/usr/bin/env python3
"""Compiled K6 host-origin failed-packet notice; deterministic CPU simulation.

Injects ONLY the trusted C-owned API27 completion fields in emulator RAM.
Never publishes text from an RF/module payload and never touches hardware.
"""
import argparse
import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tools')]
from k6_native_inbox_link_gate import gate
from k6_user_store_migrate import compact,BASE,END

def exercise(image:Path,elf:Path):
    from unicorn import UC_HOOK_CODE
    from sim.k6emu.__main__ import K6Board
    result=gate(elf,image)
    symbol={}
    for row in subprocess.check_output(['llvm-nm','-S',str(elf)],text=True).splitlines():
        p=row.split()
        if len(p)==4:symbol[p[-1]]=(int(p[0],16),int(p[1],16))
    owner=symbol['K6_SHARED_RESIDENT'][0]
    on_failed=symbol['k6_shared_probe_packet_failure'][0]&~1
    # Exact C ABI: bus.tx starts at +8; state +1; generation +8;
    # signed result +152. Never put these offsets in firmware Rust.
    with tempfile.TemporaryDirectory(prefix='k6-host-packet-fail-') as tmp:
        flash=bytearray(b'\xff'*(2*1024*1024))
        flash[0xb000:0xb004]=b'AURA'
        flash[BASE:END]=compact({})[0]
        spi=Path(tmp)/'spi.bin';spi.write_bytes(flash)
        with open(os.devnull,'w') as sink,contextlib.redirect_stdout(sink):
            board=K6Board(image,spi_image=spi,adc_inputs={0:0,1:4095},
                          collect_mmio=False)
            observations=[]
            def on_call(uc,address,size,_):
                state=uc.mem_read(owner+708+12,2)
                observations.append([state[0],state[1]])
            board.uc.hook_add(UC_HOOK_CODE,on_call,begin=on_failed,end=on_failed)
            def run():
                board.run(12_000_000,2048)
                if board.fault or board.powered_off:
                    raise RuntimeError(f'virtual CPU fault/shutdown: {board.fault}')
            def state():
                return list(board.uc.mem_read(owner+708+12,2))
            for _ in range(18):run()
            if state()!=[0,0] or len(observations)<2:
                raise RuntimeError(f'expected idle host: {state()} calls {len(observations)}')
            tx=owner+8
            # Real mailbox state, not a forged notification or text.
            board.uc.mem_write(tx+8,(42).to_bytes(4,'little'))
            board.uc.mem_write(tx+1,b'\x04') # K6MB_FAILED
            for _ in range(4):run()
            failed=state()
            if failed!=[1,1]:
                raise RuntimeError(f'failed packet not shown: {failed}')
            notice=bytes(board.uc.mem_read(owner+708+16,56))
            text=notice[30:47]
            if text!=b'MODEM UNAVAILABLE' or notice[18]!=2 or notice[19]!=1:
                raise RuntimeError(f'bad trusted notice {notice.hex()}')
            # No additional notice for the same generation, even over ticks.
            for _ in range(4):run()
            if state()!=[1,1]:raise RuntimeError('duplicate failure notification')
            # Simulate next successful packet generation: no new failure.
            board.uc.mem_write(tx+8,(43).to_bytes(4,'little'))
            board.uc.mem_write(tx+1,b'\x03') # K6MB_COMPLETE
            board.uc.mem_write(tx+152,(0).to_bytes(4,'little',signed=True))
            for _ in range(4):run()
            if state()!=[1,1]:raise RuntimeError('successful packet notified as failure')
            # Same generation now reports a rejected result: one new warning.
            board.uc.mem_write(tx+152,(2).to_bytes(4,'little',signed=True))
            for _ in range(4):run()
            second=state()
            if second!=[2,2]:raise RuntimeError(f'new failure missed: {second}')
            if spi.read_bytes()!=board.flash_data:
                raise RuntimeError('SPI mutated by host notice')
            return {'passed':True,'linked':result,
                    'initial':[0,0],'first_failure':failed,
                    'after_repeat':[1,1],'after_success':[1,1],
                    'after_rejection':second,'notice_text':text.decode(),
                    'host_poll_count':len(observations),
                    'no_arbitrary_received_text':True,
                    'no_spi_mutation':True,'physical_radio_access':False}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('image',type=Path);p.add_argument('elf',type=Path)
    a=p.parse_args()
    print(json.dumps(exercise(a.image,a.elf),indent=2))
