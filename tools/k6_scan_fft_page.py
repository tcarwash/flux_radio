#!/usr/bin/env python3
"""Offline K6S FFT page feasibility probe; never installs or flashes.

The post-capture ring is scratch only after the DMA/timer owner releases it.
This page uses the exact frame-at-scratch-end convention of API34 SURF-IQ.
CRC envelopes are for the existing cable-only format, not authentication.
"""
import argparse
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from modem import k6mod
from k6_pages import build_id
PAGE_ID=21
ARENA_BYTES=11776
LCD_RESERVE=1040
FRAME_BYTES=2692
RING_BYTES=2048


def placement(base,arena):
    if base%4 or arena!=ARENA_BYTES or not 0x20000000<=base<=0x20008000-arena:
        raise ValueError('expected aligned protected 11776-byte K6 arena')
    return base+arena-LCD_RESERVE-FRAME_BYTES


def arena_layout(elf):
    rows=subprocess.check_output(['llvm-nm','-S',str(elf)],text=True).splitlines()
    hits=[r.split() for r in rows if r.split()[-1].endswith('arena5ARENA')]
    if len(hits)!=1:raise ValueError('expected exactly one arena symbol')
    return tuple(int(x,16) for x in hits[0][:2])


def code_at(dst):
    if dst%4:raise ValueError('unaligned page address')
    k=ROOT/'c/k6'
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp);objects=[]
        for unit in ('scan_fft_page','if_scan','if_spectrum'):
            obj=d/(unit+'.o');objects.append(str(obj))
            subprocess.run(['clang','--target=thumbv6m-none-eabi','-mcpu=cortex-m0','-mthumb','-Oz','-ffreestanding','-fno-builtin','-ffunction-sections','-fdata-sections','-DK6_SCAN_LEVELS_ONLY','-I'+str(k),'-I'+str(ROOT/'c'),'-c',str(k/(unit+'.c')),'-o',str(obj)],check=True)
        # Intentionally no --just-symbols: reject any dependency on core code.
        subprocess.run(['ld.lld','--gc-sections','-T',str(k/'kp.ld'),f'--defsym=KP_ORG={dst+16:#x}','-e','kp_tab','-o',str(d/'p.elf'),*objects],check=True)
        subprocess.run(['llvm-objcopy','-O','binary','--only-section=.page',str(d/'p.elf'),str(d/'p.bin')],check=True)
        code=(d/'p.bin').read_bytes()
    magic,org,entry=struct.unpack_from('<III',code)
    if magic!=0x0115504b or org!=dst+16 or not entry&1 or not org+12<=entry-1<=org+len(code)-2:
        raise ValueError('bad FFT page table')
    return code


def envelope(dst,identity,key=None):
    if len(identity)!=8:raise ValueError('expected 8-byte firmware identity')
    image=k6mod.image(code_at(dst)+identity,0,1,key,level=1,lib=0,page=True,magic=b'K6S')
    if len(image)>RING_BYTES:raise ValueError('FFT code exceeds retired DMA ring')
    return image


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('elf',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args();base,size=arena_layout(a.elf);dst=placement(base,size)
    data=envelope(dst,build_id(a.elf));a.output.write_bytes(data)
    print(f'Offline CRC research page {PAGE_ID}: {len(data)} B at {dst:#010x}; {RING_BYTES-len(data)} B ring spare; NOT admitted to catalog')

if __name__=='__main__':main()
