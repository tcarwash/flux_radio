"""Native C staging, with simulated NOR and real keyed/cable tag verification."""
import ctypes as C
from pathlib import Path
import random
import struct
import subprocess
import sys
import pytest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
from modem import k6mod
from k6_theme_package import pack
K=ROOT/'c/k6';BASE=0x1fc000;END=0x200000;KEY=bytes(range(16))
READ=C.CFUNCTYPE(C.c_int,C.c_uint32,C.c_void_p,C.c_uint32)
PROG=READ;ERASE=C.CFUNCTYPE(C.c_int,C.c_uint32)
class Flash(C.Structure):
    _fields_=[('read',READ),('prog',PROG),('erase',ERASE)]
class Stage(C.Structure):
    _fields_=[('fl',C.POINTER(Flash)),('total',C.c_uint),('next',C.c_uint),('serial',C.c_uint),('state',C.c_uint8),('slot',C.c_uint8)]

class Nor:
    def __init__(self):
        self.mem=bytearray(b'\x00'*(END-BASE));self.events=[];self.fail_at=None;self.partial=False
        def check(a,n,op):
            assert BASE<=a<END and 0<n<=END-a,(op,a,n)
            self.events.append((op,a,n));return len(self.events)==self.fail_at
        @READ
        def read(a,dst,n):
            if check(a,n,'read'):return -1
            C.memmove(dst,bytes(self.mem[a-BASE:a-BASE+n]),n);return 0
        @PROG
        def prog(a,src,n):
            fail=check(a,n,'prog');assert (a&255)+n<=256
            p=C.string_at(src,n);off=a-BASE
            if fail and not self.partial:return -1
            for i,b in enumerate(p[:max(1,n//2)] if fail else p):self.mem[off+i]&=b
            return -1 if fail else 0
        @ERASE
        def erase(a):
            fail=check(a,4096,'erase');assert a%4096==0
            if fail:return -1
            self.mem[a-BASE:a-BASE+4096]=b'\xff'*4096;return 0
        self.flash=Flash(read,prog,erase)

@pytest.fixture(scope='module',params=['keyed','crc','placeholder'])
def engine(request,tmp_path_factory):
    d=tmp_path_factory.mktemp('stage-'+request.param);src=d/'wrap.c';src.write_text('''#include "system_stage.h"
#define E __attribute__((visibility("default")))
E int begin(kst_t*s,const kl_flash_t*f,unsigned n){return kst_begin(s,f,n);}
E int append(kst_t*s,unsigned off,const void*p,unsigned n){return kst_append(s,off,p,n);}
E int verify(kst_t*s,unsigned n){return kst_verify(s,n);}
E int read_data(kst_t*s,unsigned off,void*p,unsigned n){return kst_read(s,off,p,n);}
E void abort_stage(kst_t*s){kst_abort(s);}
E int direct(const uint8_t*p,unsigned n){return km_tag_check(p,n);}
E int entry(const uint8_t*h,const uint8_t*e,const uint8_t*b,unsigned cap){return ks_entry_research(h,e,b,cap);}
''')
    so=d/'stage.so';mode=request.param;flags=['-DKM_CABLE_ONLY'] if mode=='crc' else ['-DKM_KEY='+','.join(map(str,KEY))] if mode=='keyed' else []
    subprocess.run(['cc','-shared','-fPIC','-O2','-fvisibility=hidden','-ffunction-sections','-fdata-sections','-Wl,--gc-sections','-Wl,--no-undefined',*flags,'-I'+str(K),'-I'+str(ROOT/'c'),str(src),str(K/'system_stage.c'),str(K/'system_page.c'),str(K/'k6_mod.c'),'-o',str(so)],check=True)
    lib=C.CDLL(str(so));S=C.POINTER(Stage);P=C.c_void_p;U=C.c_uint
    for name,args in [('begin',[S,C.POINTER(Flash),U]),('append',[S,U,P,U]),('verify',[S,U]),('read_data',[S,U,P,U]),('direct',[P,U]),('entry',[P,P,P,U])]:
        f=getattr(lib,name);f.argtypes=args;f.restype=C.c_int
    lib.abort_stage.argtypes=[S];lib.abort_stage.restype=None
    return lib,mode,None if mode=='crc' else KEY

def upload(lib,s,nor,img):
    assert lib.begin(C.byref(s),C.byref(nor.flash),len(img))==0
    off=0
    while off<len(img):
        chunk=img[off:off+61];off2=off+len(chunk)
        assert lib.append(C.byref(s),off,chunk,len(chunk))==off2;off=off2

def image(key,body,serial=42,slot=24):return k6mod.image(body,0,serial,key,lib=slot,theme=True)

@pytest.mark.parametrize('n',[35,36,37,38,39,40,41,42,63,64,65,66,67,8192])
def test_streaming_tag_parity(engine,n):
    lib,mode,key=engine;payload=b'K6T\x09'+random.Random(n).randbytes(n-4);img=image(key,payload);s=Stage();nor=Nor();upload(lib,s,nor,img)
    assert lib.read_data(C.byref(s),0,C.create_string_buffer(1),1)<0
    expected=lib.direct(img,n);assert expected==(-5 if mode=='placeholder' else 0)
    r=lib.verify(C.byref(s),41);assert r==(n if expected==0 else expected)
    if expected==0:
        assert s.serial==42 and s.slot==24
        out=C.create_string_buffer(n)
        for off in range(0,n,64):assert lib.read_data(C.byref(s),off,C.byref(out,off),min(64,n-off))==0
        assert out.raw==payload
        assert lib.read_data(C.byref(s),n,out,0)==0
        if n>64:assert lib.read_data(C.byref(s),0,out,n)<0
        assert lib.read_data(C.byref(s),n,out,1)<0
        # Reset revokes authorization even though physical bytes survive.
        fresh=Stage();assert lib.read_data(C.byref(fresh),0,out,1)<0
        lib.abort_stage(C.byref(s));assert lib.read_data(C.byref(s),0,out,1)<0

@pytest.mark.parametrize('bad',['payload','tag','type','slot','length','replay','incomplete','read'])
def test_fail_closed(engine,bad):
    lib,mode,key=engine;payload=pack('flux');img=bytearray(image(key,payload));s=Stage();nor=Nor()
    if bad=='payload':img[25]^=1
    if bad=='tag':img[-1]^=1
    if bad in ('type','slot','length'):
        pos={'type':13,'slot':15,'length':4}[bad];img[pos]^=1 if bad!='slot' else 24^9
        img[-8:]=k6mod.image_tag(key,img[:-8])
    if bad=='incomplete':
        assert lib.begin(C.byref(s),C.byref(nor.flash),len(img))==0
        assert lib.append(C.byref(s),0,bytes(img[:40]),40)==40
    else:upload(lib,s,nor,bytes(img))
    if bad=='read':nor.fail_at=len(nor.events)+1
    assert lib.verify(C.byref(s),42 if bad=='replay' else 0)<0
    assert lib.read_data(C.byref(s),0,C.create_string_buffer(1),1)<0

def test_interrupted_write_and_no_restart_authorization(engine):
    lib,mode,key=engine;img=image(key,pack('classic'));s=Stage();nor=Nor()
    assert lib.begin(C.byref(s),C.byref(nor.flash),len(img))==0
    assert lib.append(C.byref(s),1,img[:1],1)<0
    assert lib.append(C.byref(s),0,img[:64],64)==64
    nor.fail_at=len(nor.events)+1;nor.partial=True
    assert lib.append(C.byref(s),64,img[64:128],64)<0
    assert s.state==0 and lib.verify(C.byref(s),0)<0
    assert lib.read_data(C.byref(Stage()),0,C.create_string_buffer(1),1)<0
    nor.fail_at=None;upload(lib,s,nor,img)
    assert lib.verify(C.byref(s),0)==(-5 if mode=='placeholder' else len(img)-24)

def test_bounds_and_executable_directory_exclusion(engine):
    lib,_,_=engine;h=b'KSD1abcdefgh'
    for a,n,ok in [(BASE-48,48,True),(BASE-44,48,False),(BASE,48,False),(END-48,48,False)]:
        assert (lib.entry(h,struct.pack('<II',a,n),b'abcdefgh',8192)>0)==ok
    s=Stage();nor=Nor();assert lib.begin(C.byref(s),C.byref(nor.flash),8217)<0 and not nor.events
    nor.fail_at=1;assert lib.begin(C.byref(s),C.byref(nor.flash),100)<0 and s.state==0

@pytest.fixture(scope='module')
def parser(tmp_path_factory):
    d=tmp_path_factory.mktemp('stage-designer');so=d/'theme.so'
    subprocess.run(['rustc','--edition=2021','--crate-type','cdylib','-O',str(ROOT/'firmware/k6-aura/theme-page-probe.rs'),'-o',str(so)],check=True)
    lib=C.CDLL(str(so));cb=C.CFUNCTYPE(C.c_bool,C.c_void_p,C.c_uint16,C.c_void_p,C.c_size_t)
    lib.theme_page_open.argtypes=[cb,C.c_void_p,C.c_void_p];lib.theme_page_open.restype=C.c_int32
    return lib,cb

@pytest.mark.parametrize('kind',['valid','inner-corrupt','inner-truncated','reader-fault'])
def test_staged_designer_parser(engine,parser,kind):
    lib,mode,key=engine;reader,cb=parser;payload=pack('flux')
    if kind=='inner-corrupt':payload=payload[:-1]+bytes([payload[-1]^1])
    if kind=='inner-truncated':payload=payload[:-1]
    img=image(key,payload);s=Stage();nor=Nor();upload(lib,s,nor,img)
    rc=lib.verify(C.byref(s),0)
    if mode=='placeholder':assert rc==-5;return
    assert rc==len(payload) # envelope authenticity is not inner schema validity
    if kind=='reader-fault':nor.fail_at=len(nor.events)+2
    @cb
    def read(_,off,dst,n):
        assert n<=48
        return lib.read_data(C.byref(s),off,dst,n)==0
    out=C.create_string_buffer(b'\xa5'*48,48)
    assert reader.theme_page_open(read,None,out)==(0 if kind=='valid' else -1)
    if kind!='valid':assert out.raw==b'\xa5'*48
    if kind=='reader-fault':assert s.state==0

@pytest.mark.parametrize('sector',range(4))
def test_each_erase_interruption(engine,sector):
    lib,_,_=engine;s=Stage();nor=Nor();nor.fail_at=1+65*sector
    assert lib.begin(C.byref(s),C.byref(nor.flash),100)<0
    assert s.state==0 and lib.verify(C.byref(s),0)<0
    assert lib.read_data(C.byref(s),0,C.create_string_buffer(1),1)<0
