#!/usr/bin/env python3
"""Real compiled Cortex-M0 Flux host + authenticated Designer K6TL lease checks.

Virtual-only K6Board, copied CRC-only laboratory loader, no physical radio,
serial device, signing key, user SPI mutation, or RF.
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
from k6_theme_package import pack
from k6_user_store_migrate import compact, BASE, END
from k6_shared_api27_link_gate import verify
from k6_install import crc16_xmodem

def symbols(elf:Path):
    out={}
    for row in subprocess.check_output(['llvm-nm','-S','-C',str(elf)],text=True).splitlines():
        p=row.split(maxsplit=3)
        if len(p)==4:
            out[p[-1]]=(int(p[0],16),int(p[1],16))
    return out

def case(image:Path,elf:Path,mode:str)->dict:
    from modem import k6mod
    from sim.k6emu.__main__ import K6Board
    from unicorn import UC_HOOK_CODE
    source='designer_lease_spoof_probe.c' if mode=='spoof' else 'designer_lease_check.c'
    code,entry=k6mod.build(str(ROOT/'c/k6/mod'/source))
    module=k6mod.image(code,entry,0x6B603036,None,level=6,lib=30)
    assert k6mod.module_name(code)==('NOT DESIGNER' if mode=='spoof' else 'DESIGNER SPI')
    theme=bytearray(pack('custom-11-0000000000000000',name='Bound Theme'))
    if mode=='corrupt':
        theme[30]^=0x8f
    private=b'FIN1\x01this is a private draft - do not reveal!'
    spi=bytearray(b'\xff'*(2*1024*1024))
    spi[0xb000:0xb004]=b'AURA'
    spi[BASE:END]=compact({29:private,30:module,31:bytes(theme)})[0]
    # WearLeveledRegion<212>: slot 0 with 16-byte bitmap header + CRC16.
    payload=bytearray(212)
    payload[161]=(33<<2)|2 if mode!='factory' else 2
    payload[7]=1
    payload[19]=36 if mode=='key' else 0
    spi[0x9010:0x9010+212]=payload
    spi[0x9010+212:0x9010+214]=crc16_xmodem(payload).to_bytes(2,'little')
    before=hashlib.sha256(spi).hexdigest()

    syms=symbols(elf)
    pending=next(v[0] for k,v in syms.items() if k.endswith('::PENDING_LIB_SLOT'))
    action=next(v[0] for k,v in syms.items() if '::PENDING_ACTION' in k)
    kmrun=syms['km_run_on_stack'][0]&~1
    with tempfile.TemporaryDirectory(prefix='k6-theme-lease-') as td:
        file=Path(td)/'test.spi';file.write_bytes(spi)
        with open(os.devnull,'w') as quiet,contextlib.redirect_stdout(quiet):
            board=K6Board(image,spi_image=file,adc_inputs={0:0,1:4095},collect_mmio=False)
            board.run(70_000_000,2048)
            if board.fault:raise RuntimeError(f'{mode}: boot fault {board.fault}')
            runs=[]
            def on_run(uc,addr,size,_):
                runs.append(board.cycles)
            board.uc.hook_add(UC_HOOK_CODE,on_run,begin=kmrun,end=kmrun)
            mark=len(board.uart_tx)
            if mode=='key':
                board.press_key('SIDE1',True)
                board.run(8_000_000,2048)
                board.press_key('SIDE1',False)
                board.run(5_000_000,2048)
            else:
                if mode in ('action','corrupt','factory','reuse','spoof'):
                    board.uc.mem_write(action,bytes([36]))
                board.uc.mem_write(pending,bytes([30]))
            for _ in range(30):
                board.run(3_000_000,2048)
                if board.fault or board.powered_off:break
                if b'K6 MOD ret=' in board.uart_tx[mark:]:break
            out=bytes(board.uart_tx[mark:])
            if board.fault or board.powered_off:
                raise RuntimeError(f'{mode}: fault/off {board.fault}')
            want=b'SPOOF DENIED' if mode=='spoof' else b'THEME LEASE VALID' if mode in ('action','key','reuse') else b'THEME LEASE DENIED'
            if want not in out:
                raise RuntimeError(f'{mode}: expected {want!r}, got {out[-500:]!r}')
            ret=36 if mode in ('action','key','reuse') else -6
            if b'K6 MOD ret='+str(ret).encode()+b' ' not in out or len(runs)!=1:
                raise RuntimeError(f'{mode}: unexpected dispatch count or return; {out[-500:]!r}')
            second=None
            if mode=='reuse':
                mark2=len(board.uart_tx)
                board.uc.mem_write(action,bytes([0]))
                board.uc.mem_write(pending,bytes([30]))
                for _ in range(24):
                    board.run(3_000_000,2048)
                    if board.fault or board.powered_off:break
                    if b'K6 MOD ret=-6 ' in board.uart_tx[mark2:]:break
                reply=bytes(board.uart_tx[mark2:])
                if b'THEME LEASE DENIED' not in reply or b'K6 MOD ret=-6 ' not in reply:
                    raise RuntimeError(f'{mode}: stale lease not revoked: {reply[-500:]!r}')
                if len(runs)!=2:
                    raise RuntimeError(f'{mode}: expected two module runs, got {len(runs)}')
                second={'dispatched':True,'return_code':-6,
                        'stale_manifest_denied':True}
            if board.flash_data!=spi:
                raise RuntimeError(f'{mode}: virtual SPI changed')
            if b'THEME LEASE ESCAPE' in out or b'THEME LEASE INVALID' in out:
                raise RuntimeError(f'{mode}: scope escaped or validator rejected a valid theme')
            return dict(mode=mode,passed=True,dispatched=len(runs),
                        return_code=ret,second_run=second,spi_unchanged=True,virtual_cycles=board.cycles,
                        cpu_fault=board.fault,
                        received=out.decode(errors='replace')[-460:])

def exercise(image:Path,elf:Path):
    gate=verify(elf,image)
    with tempfile.TemporaryDirectory() as td:
        p=Path(td)/'firmware.bin'
        subprocess.run(['llvm-objcopy','-O','binary',str(elf),str(p)],check=True)
        if p.read_bytes()!=image.read_bytes():
            raise ValueError('ELF/image mismatch')
    cases=[case(image,elf,c) for c in ('action','key','ordinary','factory','corrupt','spoof','reuse')]
    return {'passed':True,'gate':gate,'cases':cases,
            'physical_hardware':False,'spi_writes':False,
            'notes':['Only opt-in isolated CRC-loader image','Key action is injected into the virtual host state; physical key-path timing remains unproven','Does not prove flash saving']}

if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('image',type=Path);a.add_argument('elf',type=Path)
    v=a.parse_args()
    print(json.dumps(exercise(v.image,v.elf),indent=2))
