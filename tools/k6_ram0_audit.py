#!/usr/bin/env python3
"""Audit an expanded Flux ELF, using llvm-nm; fail if protected SRAM is crossed."""
import argparse
import json
import subprocess


def minimum_stack_floor(mode,arena_bytes,requested=None):
    """Extra Sotto stack floor cannot weaken historic generic validation."""
    base=4096 if arena_bytes==12800 else 2780
    if requested is None:return base
    if type(requested) is not int or not base<=requested<=16384:
        raise ValueError('Requested main stack floor cannot lower existing safety minimum')
    return requested


def audit(elf, mode="1", min_main_stack=None):
    rows = subprocess.check_output(['llvm-nm','-S',elf], text=True).splitlines()
    symbols = {}
    for line in rows:
        fields = line.split()
        if len(fields) == 4:
            addr, size, typ, name = fields
            symbols[name] = (int(addr,16),int(size,16))
    def sym(suffix):
        matches = [v for n,v in symbols.items() if n.endswith(suffix)]
        if len(matches) != 1:
            raise ValueError(f'Expected one symbol {suffix}: {matches}')
        return matches[0]
    lo,hi = sym('__sram0')[0],sym('__eram0')[0]
    assert 0x20000100 == lo <= hi <= 0x20001000, 'RAM0 protected region overlap'
    protected=('MOD_SCREEN',) + (() if mode=='gp0-pga' else ('RX_RING',))
    protected += (('APP_SLOT',) if mode in ('1','stack','gp0-pga') else ())
    for name in protected:
        addr,size=sym(name)
        assert lo <= addr and addr+size <= hi, f'{name} outside RAM0'
    if mode=='gp0-pga':
        ring_addr,ring_size=sym('RX_RING')
        assert ring_size>=256 and ring_addr>=0x20001028, 'GP0 bench UART ring still in protected RAM0'
    base,size=sym('arena5ARENA')
    top=sym('_stack_start')[0]
    end=sym('__euninit')[0]
    assert sym('__sheap')[0] == end, 'heap/stack paint starts outside main RAM'
    assert sym('_stack_end')[0] == end, 'stack floor outside main RAM'
    allowed = ((12800,) if mode=="gp0-pga" else (14976,) if mode=="1" else ((11776,12800) if mode=="stack" else (11776,)))
    assert size in allowed and 0x20001028 <= base < base+size <= end < top <= 0x20005ff0
    floor=minimum_stack_floor(mode,size,min_main_stack)
    assert top-end >= floor, f'main stack headroom {top-end} B below {floor} B'
    if mode=='gp0-pga':
        assert 0x20001000-hi >= 256, 'GP0 PGA protected RAM0 headroom below 256B'
    return {'arena_base':hex(base),'arena_bytes':size,'ram0_used':hi-lo,'ram0_free':0x20001000-hi,'stack_reservation':top-end}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('elf');p.add_argument('--mode',choices=['1','small','stack','gp0-pga'],default='1');p.add_argument('--min-main-stack',type=int);a=p.parse_args()
    print(json.dumps(audit(a.elf,a.mode,a.min_main_stack),indent=2))
