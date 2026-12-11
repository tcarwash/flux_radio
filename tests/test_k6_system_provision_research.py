"""Actual C transaction, simulated NOR only. No serial or physical access."""
import ctypes as ct
import struct
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from k6_system_page_layout import pack_research_bank
from modem import k6mod

BASE, END, SECTOR = 0x19c000, 0x200000, 4096
ARENA, BUILD = 0x200017d4, b'fluxdemo'
READ = ct.CFUNCTYPE(ct.c_int, ct.c_uint32, ct.c_void_p, ct.c_uint32)
PROG = READ
ERASE = ct.CFUNCTYPE(ct.c_int, ct.c_uint32)

class Flash(ct.Structure):
    _fields_ = [('read', READ), ('prog', PROG), ('erase', ERASE)]

class State(ct.Structure):
    _fields_ = [('next_address', ct.c_uint32), ('erased_until', ct.c_uint32),
                ('arena', ct.c_uint32), ('build', ct.c_uint8 * 8),
                ('next_index', ct.c_uint8), ('active', ct.c_uint8)]

class Nor:
    def __init__(self, raw=None, fail_at=None, torn=False):
        self.raw = bytearray(raw if raw is not None else b'\xff'*(END-BASE))
        self.fail_at = fail_at
        self.torn = torn
        self.mutations = 0
        self.addresses = []
        self.flash = Flash(READ(self.read), PROG(self.prog), ERASE(self.erase))

    def read(self, addr, buf, n):
        if not BASE <= addr <= END-n:
            return -1
        ct.memmove(buf, bytes(self.raw[addr-BASE:addr-BASE+n]), n)
        return 0

    def change(self, addr, data, erase=False):
        if not BASE <= addr <= END-len(data):
            return -1
        self.mutations += 1
        self.addresses.append((addr,len(data)))
        failure = self.mutations == self.fail_at
        if failure and not self.torn:
            return -1
        if failure:
            data=data[:len(data)//2]
        for i,b in enumerate(data):
            at=addr-BASE+i
            self.raw[at] = b if erase else self.raw[at]&b
        return -1 if failure else 0

    def prog(self, addr, buf, n):
        if n > 256 or addr//256 != (addr+n-1)//256:
            return -1
        return self.change(addr,ct.string_at(buf,n))

    def erase(self, addr):
        if addr%SECTOR:
            return -1
        return self.change(addr,b'\xff'*SECTOR,True)

@pytest.fixture(scope='module')
def c_api(tmp_path_factory):
    d=tmp_path_factory.mktemp('system-provision')
    k=ROOT/'c/k6'
    # Export only the wrappers: unused module engine functions are GC'd.
    wrapper=d/'wrapper.c'
    wrapper.write_text("""
#include "system_provision_research.h"
#define EXPORT __attribute__((visibility("default")))
EXPORT int begin(ks_provision_t*s,const kl_flash_t*f,unsigned a,const uint8_t*b) {return ks_provision_begin(s,f,a,b);}
EXPORT int page(ks_provision_t*s,const kl_flash_t*f,const uint8_t*p,unsigned n) {return ks_provision_page(s,f,p,n);}
EXPORT int finish(ks_provision_t*s,const kl_flash_t*f) {return ks_provision_finish(s,f);}
""")
    so=d/'test.so'
    subprocess.run(['clang','-shared','-fPIC','-Oz','-fvisibility=hidden',
                    '-ffunction-sections','-fdata-sections','-Wl,--gc-sections',
                    '-Wl,--no-undefined','-DKM_CABLE_ONLY','-I'+str(k),'-I'+str(ROOT/'c'),
                    str(wrapper),str(k/'system_page.c'),str(k/'system_provision_research.c'),
                    str(k/'k6_mod.c'),'-o',str(so)],check=True)
    lib=ct.CDLL(str(so))
    args=[ct.POINTER(State),ct.POINTER(Flash)]
    lib.begin.argtypes=args+[ct.c_uint32,ct.c_char_p]
    lib.page.argtypes=args+[ct.c_char_p,ct.c_uint]
    lib.finish.argtypes=args
    return lib

def make_page(id, offset, count, *, build=BUILD, body=1200):
    org=ARENA+offset+16
    code=struct.pack('<II',0x504b|id<<16|count<<24,org)
    code+=struct.pack('<'+'I'*count,*[(org+8+4*count)|1]*count)
    code+=b'\x70\x47'*(body//2)+build
    return k6mod.image(code,0,1,None,level=1,lib=0,page=True,magic=b'K6S')

@pytest.fixture
def pages():
    return [make_page(18,0,2),make_page(20,0,1),make_page(21,8044,1),
            make_page(22,7664,1,body=2200),make_page(23,0,1,body=3500)]

def transaction(lib,nor,pages):
    state=State()
    rc=lib.begin(ct.byref(state),ct.byref(nor.flash),ARENA,BUILD)
    if rc<0:return rc,state
    assert nor.raw[:4]!=b'KSD1'
    for p in pages:
        rc=lib.page(ct.byref(state),ct.byref(nor.flash),p,len(p))
        if rc<0:return rc,state
        assert rc==len(p) and nor.raw[:4]!=b'KSD1'
    return lib.finish(ct.byref(state),ct.byref(nor.flash)),state

def test_complete_exact_bank(c_api,pages):
    nor=Nor()
    rc,state=transaction(c_api,nor,pages)
    assert rc==0 and not state.active
    assert nor.raw==pack_research_bank(pages,ARENA,BUILD,include_draw=True,include_theme=True)
    assert all(BASE<=a and a+n<=0x1fc000 for a,n in nor.addresses)

def test_reject_invalid_and_incomplete(c_api,pages):
    nor=Nor();s=State()
    assert c_api.begin(ct.byref(s),ct.byref(nor.flash),ARENA,BUILD)==0
    for p in (pages[1],make_page(18,4,2),make_page(18,0,1),
              make_page(18,0,2,build=b'wrong-id'),make_page(18,0,2,body=2048),
              pages[0][:-1]+bytes([pages[0][-1]^1])):
        before=nor.mutations
        assert c_api.page(ct.byref(s),ct.byref(nor.flash),p,len(p))<0
        assert nor.mutations==before and s.next_index==0
    assert c_api.finish(ct.byref(s),ct.byref(nor.flash))<0
    assert nor.raw[:4]!=b'KSD1'
    assert c_api.page(ct.byref(s),ct.byref(nor.flash),pages[0],len(pages[0]))==len(pages[0])
    before=nor.mutations
    assert c_api.page(ct.byref(s),ct.byref(nor.flash),pages[0],len(pages[0]))<0
    assert nor.mutations==before

@pytest.mark.parametrize('torn',[False,True])
def test_every_mutation_interruption(c_api,pages,torn):
    reference=Nor()
    assert transaction(c_api,reference,pages)[0]==0
    # Use an existing valid bank with a different final page. Interrupted
    # installation must never publish a mix under a valid directory.
    oldpages=pages[:-1]+[make_page(23,0,1,body=3498)]
    old=pack_research_bank(oldpages,ARENA,BUILD,include_draw=True,include_theme=True)
    for i in range(1,reference.mutations+1):
        nor=Nor(old,fail_at=i,torn=torn)
        rc,state=transaction(c_api,nor,pages)
        assert rc<0 and not state.active
        if nor.raw[:4]==b'KSD1':
            assert nor.raw==old or nor.raw==reference.raw
        # Fresh session re-erases directory and used payload sectors.
        nor.fail_at=None
        assert transaction(c_api,nor,pages)[0]==0
        assert nor.raw==reference.raw

def test_actual_linked_research_bank(c_api):
    import os
    d=os.environ.get('K6_LINKED_PAGE_BANK')
    if not d:pytest.skip('set K6_LINKED_PAGE_BANK')
    d=Path(d)
    import json
    r=json.loads((d/'receipt.json').read_text())
    assert r['research_only'] and r['arena_base']==ARENA
    pages=[(d/f'page{i}.k6s').read_bytes() for i in (18,20,21,22,23)]
    nor=Nor();s=State()
    assert c_api.begin(ct.byref(s),ct.byref(nor.flash),ARENA,bytes.fromhex(r['build_id']))==0
    for p in pages:assert c_api.page(ct.byref(s),ct.byref(nor.flash),p,len(p))==len(p)
    assert c_api.finish(ct.byref(s),ct.byref(nor.flash))==0
    assert nor.raw==(d/'research-bank.bin').read_bytes()
