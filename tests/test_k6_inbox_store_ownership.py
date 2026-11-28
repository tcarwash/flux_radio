"""Exercise the typed inbox adapter against real C KUL2 NOR transactions."""
import ctypes as C
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import zlib
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
from k6_user_object_ids import INBOX_OBJECT_ID as ID
from k6_inbox_store import inspect
from k6_user_store_migrate import upgrade, objects, recovery_inventory
from test_k6_user_store import Nor, Dir, Flash

SHIM = r'''
#include "k6_inbox_store.h"
_Static_assert(KU_OBJECT_INBOX>=KL_SLOTS && KU_OBJECT_INBOX<KU_IDS,"namespace");
unsigned inbox_id(void){return KU_OBJECT_INBOX;}
int read_inbox(ku_dir_t *d,const kl_flash_t *f,uint8_t *s,unsigned *n,unsigned c,unsigned e){
 return k6is_read(d,f,s,n,c,e);}
int save_inbox(ku_dir_t *d,const kl_flash_t *f,const uint8_t *p,unsigned n,uint8_t *s,unsigned c,unsigned e){
 return k6is_save(d,f,p,n,s,c,e);}
int remove_inbox(ku_dir_t *d,const kl_flash_t *f,uint8_t *s,unsigned c,unsigned e){
 return k6is_remove(d,f,s,c,e);}
'''
@pytest.fixture(scope='module')
def lib(tmp_path_factory):
    path=tmp_path_factory.mktemp('inbox_owner')
    src=path/'shim.c';src.write_text(SHIM)
    so=path/'shim.so'
    subprocess.run(['cc','-shared','-fPIC','-O2','-Wall','-Wextra','-Werror',
                    '-I',str(ROOT/'c/k6/mod'),str(src),
                    '-Wno-misleading-indentation','-o',str(so),
                    str(ROOT/'c/k6/user_store.c')],check=True,capture_output=True)
    l=C.CDLL(str(so))
    prefix=[C.POINTER(Dir),C.POINTER(Flash)]
    l.ku_put.argtypes=prefix+[C.c_uint,C.c_char_p,C.c_uint]
    l.read_inbox.argtypes=prefix+[C.c_void_p,C.POINTER(C.c_uint),C.c_uint,C.c_uint]
    l.save_inbox.argtypes=prefix+[C.c_char_p,C.c_uint,C.c_void_p,C.c_uint,C.c_uint]
    l.remove_inbox.argtypes=prefix+[C.c_void_p,C.c_uint,C.c_uint]
    l.ku_theme_put.argtypes=[C.POINTER(Flash),C.c_uint,C.c_char_p,C.c_uint]
    l.ku_theme_remove.argtypes=[C.POINTER(Flash),C.c_uint]
    return l

def snapshot(text=b'HELLO',nonce=1):
    header=struct.pack('<4sBBHI',b'FIN1',1,1,0,nonce)
    entry=struct.pack('<HIBB8s24s',0x200,nonce,1,len(text),b'K7ABC',text)
    raw=header+entry
    return raw+struct.pack('<I',zlib.crc32(raw))

def save(n,data,consent=1,exclusive=1):
    scratch=C.create_string_buffer(136)
    return n.lib.save_inbox(C.byref(n.dir),C.byref(n.flash),data,len(data),scratch,consent,exclusive)

def read(n,consent=1,exclusive=1):
    scratch=C.create_string_buffer(136);length=C.c_uint(999)
    rc=n.lib.read_inbox(C.byref(n.dir),C.byref(n.flash),scratch,C.byref(length),consent,exclusive)
    return rc,bytes(scratch[:min(length.value,136)]),length.value

def remove(n,consent=1,exclusive=1):
    return n.lib.remove_inbox(C.byref(n.dir),C.byref(n.flash),C.create_string_buffer(136),consent,exclusive)

@pytest.fixture
def nor(lib):
    n=Nor(lib);assert n.call('format')==0
    return n

def test_namespace_and_absent(nor):
    assert nor.lib.inbox_id()==ID==240
    assert inspect(nor.data)==dict(id=ID,state='absent',bytes=0)
    assert read(nor)[0]==2 and remove(nor)==2

def test_save_read_noop_remove_and_unrelated_objects(nor):
    assert nor.put(17,b'OTHER')==0
    raw=snapshot()
    assert save(nor,raw)==0
    assert read(nor)==(0,raw,len(raw))
    assert inspect(nor.data)==dict(id=ID,state='valid_fin1',bytes=len(raw))
    ops=nor.ops
    assert save(nor,raw)==1 and nor.ops==ops
    assert remove(nor)==0
    assert read(nor)[0]==2 and nor.get(17)==b'OTHER'
    # Logical removal does not promise secure erasure.
    assert raw in nor.data

@pytest.mark.parametrize('consent,exclusive',[(0,1),(1,0),(2,1),(1,2)])
def test_denied_does_not_mutate(nor,consent,exclusive):
    assert save(nor,snapshot())==0
    before=bytes(nor.data);ops=nor.ops
    assert read(nor,consent,exclusive)[0]==-20
    assert save(nor,snapshot(b'NEW'),consent,exclusive)==-20
    assert remove(nor,consent,exclusive)==-20
    assert bytes(nor.data)==before and nor.ops==ops

@pytest.mark.parametrize('foreign',[b'UNKNOWN',b'FIN1'+b'\0'*20,b'x'*137,
                                   b'FIN1\x02'+b'\0'*20])
def test_collision_never_overwritten_or_removed(nor,foreign):
    assert nor.put(ID,foreign)==0
    before=bytes(nor.data);ops=nor.ops
    assert read(nor)[0]==-21
    assert save(nor,snapshot())==-21
    assert remove(nor)==-21
    assert inspect(nor.data)['state']=='collision'
    assert nor.ops==ops and bytes(nor.data)==before

def test_invalid_new_object_and_legacy_media(lib,nor):
    before=bytes(nor.data);ops=nor.ops
    assert save(nor,b'FIN1')==-22
    assert bytes(nor.data)==before and nor.ops==ops
    n=Nor(lib)
    assert save(n,snapshot())<0 and n.ops==0

def test_legacy_theme_api_cannot_touch_reserved_id(nor):
    assert save(nor,snapshot())==0
    before=bytes(nor.data);ops=nor.ops
    assert nor.lib.ku_theme_remove(C.byref(nor.flash),ID)==-6
    assert nor.lib.ku_theme_put(C.byref(nor.flash),ID,b'K6T',3)==-6
    assert bytes(nor.data)==before and nor.ops==ops

def test_reopen_stale_directory_and_preserve_unknown_during_compaction(nor):
    stale=Nor(nor.lib,nor.data)
    assert stale.call('open')==0
    assert nor.put(ID,b'OPAQUE')==0
    stale.data[:]=nor.data
    assert save(stale,snapshot())==-21
    assert stale.get(ID)==b'OPAQUE'
    compacted,_=upgrade(stale.data)
    assert objects(compacted)[ID]==b'OPAQUE'
    assert not next(r for r in recovery_inventory(compacted) if r['id']==ID)['recovery_eligible']

def test_interrupted_typed_replacement(nor):
    old,new=snapshot(b'OLD',1),snapshot(b'NEW',2)
    assert save(nor,old)==0
    assert nor.put(17,b'OTHER')==0
    initial=bytes(nor.data)
    probe=Nor(nor.lib,initial)
    assert save(probe,new)==0
    for cut in range(1,probe.ops+1):
        n=Nor(nor.lib,initial);n.limit=cut
        save(n,new)
        recovered=Nor(nor.lib,n.data)
        rc,data,_=read(recovered)
        assert rc==0 and data in (old,new)
        assert recovered.get(17)==b'OTHER'

def test_thumb_compile(tmp_path):
    clang=shutil.which('clang')
    if not clang:pytest.skip('no clang')
    src=tmp_path/'shim.c';src.write_text(SHIM)
    subprocess.run([clang,'--target=thumbv6m-none-eabi','-mcpu=cortex-m0','-mthumb',
                    '-Oz','-ffreestanding','-fno-builtin','-Wall','-Werror',
                    '-I',str(ROOT/'c/k6/mod'),'-c',str(src),'-o',str(tmp_path/'shim.o')],
                   check=True,capture_output=True)
