"""Opt-in notifications snapshot encoded by C and stored via real KUL2 allocator.

No direct SPI hardware. Includes power-cut fault injections against existing
transactional user store. No KUL2 object ID is reserved or automatically
written by production firmware in this change.
"""
from pathlib import Path
import ctypes as C
import subprocess
import shutil
import zlib
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
MOD=ROOT/'c/k6/mod'
sys.path.insert(0,str(ROOT/'tools'))

class Notice(C.Structure):
    _fields_=[('sequence',C.c_uint32),('created_ms',C.c_uint32),
              ('ttl_ms',C.c_uint32),('nonce',C.c_uint32),('source',C.c_uint16),
              ('kind',C.c_uint8),('action',C.c_uint8),('unread',C.c_uint8),
              ('length',C.c_uint8),('callsign',C.c_uint8*8),('text',C.c_uint8*24)]

SHIM=r'''
#include "k6_inbox_snapshot.h"
static k6sn_box_t shelf;
void reset(void){k6sn_init(&shelf);}
int publish(uint16_t source, uint8_t kind, uint8_t action,
            const uint8_t *call, const uint8_t *text,unsigned n,
            uint32_t nonce,uint32_t ttl,uint32_t *seq){
 return k6sn_publish(&shelf,10,source,kind,action,source==0,
                     call,text,n,nonce,ttl,seq);
}
int ack(uint32_t seq){uint8_t intent=0;
 return k6sn_user_action(&shelf,seq,K6SN_ACT_ACK,1,&intent);}
int pack(uint8_t *out,unsigned cap,unsigned consent,unsigned *length){
 return k6ns_pack(&shelf,out,cap,consent,length);}
int restore(const uint8_t *in,unsigned n,unsigned consent,uint32_t now){
 return k6ns_restore(&shelf,in,n,consent,now);}
unsigned count(void){return shelf.count;}
unsigned unread(void){return shelf.unread;}
uint32_t generation(void){return shelf.generation;}
int get(unsigned index,k6sn_notice_t *out){return k6sn_get(&shelf,index,out);}
uint32_t crc(const uint8_t *buf,unsigned n){return k6ns_crc(buf,n);}
'''

@pytest.fixture(scope='module')
def lib(tmp_path_factory):
    if not shutil.which('cc'):pytest.skip('Host C compiler unavailable')
    folder=tmp_path_factory.mktemp('inbox_snapshot')
    src=folder/'codec.c';src.write_text(SHIM)
    obj=folder/'codec.so'
    subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror',
                    '-shared','-fPIC','-I',str(MOD),str(src),'-o',str(obj)],
                   check=True,capture_output=True,timeout=20)
    c=C.CDLL(str(obj))
    signatures={
        'reset':([],None),
        'publish':([C.c_uint16,C.c_uint8,C.c_uint8,C.c_char_p,C.c_char_p,C.c_uint,
                    C.c_uint32,C.c_uint32,C.POINTER(C.c_uint32)],C.c_int),
        'ack':([C.c_uint32],C.c_int),
        'pack':([C.c_void_p,C.c_uint,C.c_uint,C.POINTER(C.c_uint)],C.c_int),
        'restore':([C.c_void_p,C.c_uint,C.c_uint,C.c_uint32],C.c_int),
        'count':([],C.c_uint), 'unread':([],C.c_uint),
        'generation':([],C.c_uint32),
        'get':([C.c_uint,C.POINTER(Notice)],C.c_int),
        'crc':([C.c_void_p,C.c_uint],C.c_uint32),
    }
    for name,(args,res) in signatures.items():
        f=getattr(c,name);f.argtypes=args;f.restype=res
    return c

@pytest.fixture
def box(lib):
    lib.reset()
    return lib


def publish(c,source=0x200,kind=4,action=2,text=b'CQ hello',nonce=1,call=b'K7ABC\0\0\0',ttl=3600000):
    seq=C.c_uint32()
    rc=c.publish(source,kind,action,call if source else None,text,len(text),nonce,ttl,C.byref(seq))
    return rc,seq.value


def pack(c,consent=1,cap=136):
    out=C.create_string_buffer(136)
    n=C.c_uint(999)
    rc=c.pack(out,cap,consent,C.byref(n))
    return rc,bytes(out[:min(n.value,136)]),n.value


def restore(c,blob,consent=1,now=1000):
    data=C.create_string_buffer(blob,len(blob))
    return c.restore(data,len(blob),consent,now)


def get(c,i):
    n=Notice()
    rc=c.get(i,C.byref(n))
    return rc,n


def valid_snapshot(c):
    assert publish(c,source=0x200,nonce=7,text=b'HELLO FROM K7ABC')[0]==0
    _,seq=publish(c,source=0x201,nonce=9,text=b'QSL THANKS',ttl=0)
    assert seq==2
    assert c.ack(seq)==0
    # Never put a trusted system error on user-readable persistent storage.
    assert publish(c,source=0,kind=2,action=3,text=b'BATTERY LOW',nonce=10)[0]==0
    rc,raw,n=pack(c)
    assert rc==0 and n==96  # 12 + 2*40 + 4 CRC
    return raw


def test_no_consent_never_serializes_or_restores(box):
    assert publish(box)[0]==0
    rc,raw,n=pack(box,consent=0)
    assert rc==-2 and n==999
    assert raw==b'\0'*136
    saved=pack(box)[1]
    box.reset()
    assert restore(box,saved,consent=0)==-2
    assert box.count()==0


def test_opt_in_exact_format_python_crc_and_no_system_events(box):
    raw=valid_snapshot(box)
    assert raw[:4]==b'FIN1' and raw[4:8]==bytes([1,2,0,0])
    assert int.from_bytes(raw[8:12],'little')==3
    assert len(raw)==96 and len(raw)<=136
    assert zlib.crc32(raw[:-4])==int.from_bytes(raw[-4:],'little')
    assert box.crc(C.create_string_buffer(b'123456789'),9)==0xCBF43926
    assert raw[12:14]==(0x200).to_bytes(2,'little')
    assert raw[14:18]==(7).to_bytes(4,'little')
    assert raw[18]==1 and raw[19]==len(b'HELLO FROM K7ABC')
    assert raw[20:28]==b'K7ABC\0\0\0'
    assert raw[28:28+len(b'HELLO FROM K7ABC')]==b'HELLO FROM K7ABC'
    assert raw[52:54]==(0x201).to_bytes(2,'little')
    assert raw[58]==0  # read/ACKed item stays read after restore
    assert b'BATTERY LOW' not in raw
    # Serialization never mutates the original RAM mailbox.
    assert box.count()==3 and box.unread()==2


def test_round_trip_after_simulated_power_cycle(box):
    raw=valid_snapshot(box)
    box.reset()
    assert box.count()==0
    assert restore(box,raw)==0
    assert box.count()==2 and box.unread()==1
    assert box.generation()==5
    _,first=get(box,0)
    _,second=get(box,1)
    assert first.kind==second.kind==4
    assert first.action==second.action==2
    assert first.source==0x200 and second.source==0x201
    assert bytes(first.text[:first.length])==b'HELLO FROM K7ABC'
    assert bytes(second.text[:second.length])==b'QSL THANKS'
    assert first.unread==1 and second.unread==0
    assert first.ttl_ms==second.ttl_ms==0  # explicit persistent opt-in
    assert first.created_ms==second.created_ms==1000
    assert get(box,2)[0]==-3
    assert publish(box,source=0x200,nonce=7,text=b'REPLAY')[0]==1
    assert box.unread()==1  # dedupe retained across restore


def test_corruption_truncation_future_version_and_padding_do_not_mutate_box(box):
    valid=valid_snapshot(box)
    box.reset()
    before=(box.count(),box.unread(),box.generation())
    broken=[]
    for n in range(len(valid)):
        broken.append(valid[:n])
    bad=bytearray(valid);bad[28]^=0x01;broken.append(bytes(bad))
    bad=bytearray(valid);bad[4]=9;broken.append(bytes(bad))
    bad=bytearray(valid);bad[6]=1;broken.append(bytes(bad))
    bad=bytearray(valid);bad[19]=1;broken.append(bytes(bad))
    # Even when attacker recalculates the CRC, bad action/source/callsign/
    # padding is refused before any RAM state mutation.
    for offset,value in ((13,0),(20,0xFF),(28,0x0A),(18,2)):
        bad=bytearray(valid)
        bad[offset]=value
        bad[-4:]=zlib.crc32(bad[:-4]).to_bytes(4,'little')
        broken.append(bytes(bad))
    for i,blob in enumerate(broken):
        assert restore(box,blob)<0, (i,len(blob),blob[:18].hex())
        assert (box.count(),box.unread(),box.generation())==before


def test_crc_is_integrity_only_not_authentication(box):
    raw=bytearray(valid_snapshot(box))
    raw[29]=ord('@')  # altered but still printable text
    raw[-4:]=zlib.crc32(raw[:-4]).to_bytes(4,'little')
    box.reset()
    assert restore(box,bytes(raw))==0
    assert bytes(get(box,0)[1].text[:16])==b'H@LLO FROM K7ABC'
    # The restore result is inert inbox text, never instructions or commands.
    assert get(box,0)[1].action==2


def test_restore_busy_shelf_is_never_overwritten(box):
    raw=valid_snapshot(box)
    assert restore(box,raw)==-5
    assert box.count()==3


def test_output_buffer_truncation_never_writes_or_sets_length(box):
    assert publish(box)[0]==0
    rc,raw,n=pack(box,cap=1)
    assert rc==-3 and n==999 and raw==b'\0'*136


def test_explicit_empty_snapshot_can_clear_persistent_archive_after_reset(box):
    rc,raw,n=pack(box)
    assert rc==0 and n==16 and raw[:6]==b'FIN1\x01\0'
    box.reset()
    assert restore(box,raw)==0
    assert box.count()==box.unread()==0


def test_two_unread_per_source_and_reserved_system_slot_survive_restore(box):
    assert publish(box,source=0x200,nonce=1)[0]==0
    assert publish(box,source=0x200,nonce=2)[0]==0
    assert publish(box,source=0x201,nonce=3)[0]==0
    rc,raw,n=pack(box)
    assert (rc,n)==(0,136)
    box.reset()
    assert restore(box,raw)==0
    assert box.count()==box.unread()==3
    assert publish(box,source=0x200,nonce=4)[0]==-2
    assert publish(box,source=0,kind=2,action=3,nonce=11)[0]==0
    assert box.count()==4


def test_python_read_only_decoder_byte_exact_with_c_and_requires_consent(box):
    from k6_inbox_snapshot import decode
    raw=valid_snapshot(box)
    with pytest.raises(PermissionError):decode(raw)
    parsed=decode(raw,consent=True)
    assert parsed.generation==3
    assert [(i.source_id,i.nonce,i.unread,i.callsign,i.text) for i in parsed.items]==[
        (0x200,7,True,'K7ABC','HELLO FROM K7ABC'),
        (0x201,9,False,'K7ABC','QSL THANKS')]
    bad=bytearray(raw);bad[28]=0xFF
    with pytest.raises(ValueError,match='CRC'):decode(bytes(bad),consent=True)
    bad=bytearray(raw);bad[28]=10
    bad[-4:]=zlib.crc32(bad[:-4]).to_bytes(4,'little')
    with pytest.raises(ValueError,match='entry'):decode(bytes(bad),consent=True)


def test_at_most_three_inbox_items_are_serialized(box):
    for id in (0x200,0x201,0x202):
        assert publish(box,source=id,nonce=id)[0]==0
    assert publish(box,source=0,kind=2,action=3,nonce=7)[0]==0
    assert pack(box)[2]==136
    # The reservation prevents a 4th module inbox message.
    assert publish(box,source=0x203,nonce=8)[0]==-2


def test_m0_object_compiles_without_libc_and_no_flash_operations(tmp_path):
    clang=shutil.which('clang')
    if not clang:pytest.skip('No M0 target compiler')
    source=tmp_path/'archive.c'
    source.write_text('''#include "k6_inbox_snapshot.h"\n
int pack(uint8_t *out){ k6sn_box_t b; unsigned n=0;
 k6sn_init(&b); return k6ns_pack(&b,out,K6NS_MAX_LEN,1,&n) ? -1 : (int)n;
}\n''')
    obj=tmp_path/'archive.o'
    subprocess.run([clang,'--target=thumbv6m-none-eabi','-mcpu=cortex-m0',
                    '-mthumb','-Oz','-fropi','-ffreestanding','-fno-builtin',
                    '-Wall','-Werror','-I',str(MOD),'-c',str(source),'-o',str(obj)],
                   check=True,capture_output=True,timeout=20)
    assert 0<obj.stat().st_size<5000


@pytest.fixture(scope='module')
def store_lib(tmp_path_factory):
    if not shutil.which('cc'):pytest.skip('No KUL2 host toolchain')
    path=tmp_path_factory.mktemp('kul2_inbox')/'store.so'
    subprocess.run(['cc','-shared','-fPIC','-O2',str(ROOT/'c/k6/user_store.c'),
                    '-o',str(path)],check=True,capture_output=True,timeout=20)
    lib=C.CDLL(str(path))
    # Exact same C allocator used by existing KUL2 fault-injection tests.
    sys.path.insert(0,str(ROOT/'tests'))
    from test_k6_user_store import Dir, Flash
    lib.ku_put.argtypes=[C.POINTER(Dir),C.POINTER(Flash),C.c_uint,C.c_char_p,C.c_uint]
    return lib


def test_kul2_existing_allocator_roundtrip_and_unrelated_objects(box,store_lib):
    from test_k6_user_store import Nor
    from k6_user_store_migrate import objects,usage,locations
    original=valid_snapshot(box)
    radio=Nor(store_lib)
    # Test fixture explicitly formats a simulated 512KiB bytearray; the
    # production codec itself NEVER formats, chooses an ID or writes SPI.
    assert radio.call('format')==0
    assert radio.put(17,b'OTHER USER DATA')==0
    assert radio.put(200,original)==0  # ID selected by *test harness only*
    assert radio.call('open')==0
    assert radio.get(200)==original
    assert radio.get(17)==b'OTHER USER DATA'
    assert len(original)<=136
    assert objects(radio.data)[200]==original
    assert usage(locations(radio.data))['objects']==2
    box.reset()
    assert restore(box,radio.get(200))==0
    assert box.count()==2 and box.unread()==1


def test_kul2_interrupted_object_replacement_recovers_old_or_new(box,store_lib):
    from test_k6_user_store import Nor
    original=valid_snapshot(box)
    box.reset()
    assert publish(box,source=0x200,nonce=42,text=b'NEW DIRECT MESSAGE')[0]==0
    new=pack(box)[1]
    assert new!=original
    radio=Nor(store_lib)
    assert radio.call('format')==0
    assert radio.put(200,original)==0
    assert radio.put(17,b'NO OVERWRITE')==0
    initial=bytes(radio.data)
    probe=Nor(store_lib,initial)
    assert probe.call('open')==0
    assert probe.put(200,new)==0
    assert probe.ops>=3
    for cut in range(1,probe.ops+1):
        half=Nor(store_lib,initial)
        assert half.call('open')==0
        half.limit=cut
        half.put(200,new)
        recovered=Nor(store_lib,half.data)
        assert recovered.call('open')==0
        assert recovered.get(200) in (original,new)
        assert recovered.get(17)==b'NO OVERWRITE'
        box.reset()
        assert restore(box,recovered.get(200))==0
        assert box.count() in (1,2)
    # The codec does not silently rewrite KUL2 or erase unrelated objects.


def test_duplicate_identity_and_callsign_padding_cannot_bypass_crc_validation(box):
    from k6_inbox_snapshot import decode
    source=bytearray(valid_snapshot(box))
    for patch in ('duplicate','pad'):
        raw=bytearray(source)
        if patch=='duplicate':
            raw[52:58]=raw[12:18]  # second source/nonce duplicates first
        else:
            raw[27]=ord('Z')       # nonzero station byte after NUL padding
        raw[-4:]=zlib.crc32(raw[:-4]).to_bytes(4,'little')
        box.reset()
        assert restore(box,bytes(raw))==-4
        assert box.count()==box.unread()==box.generation()==0
        with pytest.raises(ValueError):decode(bytes(raw),consent=True)


def test_missing_callsign_remains_explicit_unknown_not_forged_station(box):
    from k6_inbox_snapshot import decode
    assert publish(box,source=0x233,nonce=1,call=None,text=b'NO CALL SIGN')[0]==0
    rc,raw,n=pack(box)
    assert rc==0
    parsed=decode(raw,consent=True)
    assert parsed.items[0].callsign==''
    box.reset()
    assert restore(box,raw)==0
    assert bytes(get(box,0)[1].callsign)==b'\0'*8
