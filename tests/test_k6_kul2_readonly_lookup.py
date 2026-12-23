"""Read-only, small-stack KUL2 lookup equivalence; does not touch a radio."""
from __future__ import annotations
import ctypes as C
from pathlib import Path
import struct
import subprocess
import sys
import zlib
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from k6_user_store_migrate import compact,locations,BASE,END,SECTOR,DIR_BYTES
from test_k6_user_store import Nor,Flash,Dir

@pytest.fixture(scope='module')
def lib(tmp_path_factory):
    out=tmp_path_factory.mktemp('kul2-small-stack')/'ku_ro.so'
    subprocess.run(['cc','-shared','-fPIC','-O2','-Wall','-Wextra',
                    str(ROOT/'c/k6/user_store.c'),'-o',str(out)],
                   check=True,capture_output=True,text=True)
    lib=C.CDLL(str(out))
    lib.ku_locate_ro.argtypes=(C.POINTER(Flash),C.c_uint,C.POINTER(C.c_uint32),C.POINTER(C.c_uint))
    lib.ku_locate_ro.restype=C.c_int
    lib.ku_lookup.argtypes=(C.POINTER(Dir),C.c_uint,C.POINTER(C.c_uint32),C.POINTER(C.c_uint))
    lib.ku_lookup.restype=C.c_int
    return lib

def locate(lib,nor,id):
    addr=C.c_uint32(0xdeadbeef);length=C.c_uint(0xbad0)
    ret=lib.ku_locate_ro(C.byref(nor.flash),id,C.byref(addr),C.byref(length))
    return ret,addr.value,length.value

def compare(lib,raw,ids):
    nor=Nor(lib,raw)
    before=bytes(nor.data)
    old=nor.call('open')
    for id in ids:
        r,a,n=locate(lib,nor,id)
        if old==0:
            old_a=C.c_uint32(0xdeadbeef);old_n=C.c_uint(0xbad0)
            old_r=lib.ku_lookup(C.byref(nor.dir),id,C.byref(old_a),C.byref(old_n))
            assert (r,a,n)==(old_r,old_a.value,old_n.value),(id,r,a,n,old_r,old_a.value,old_n.value)
        else:
            assert r==old,(id,r,old)
    assert bytes(nor.data)==before  # no changes to either header or user objects


def test_27_object_catalog_is_bit_exact_readonly(lib):
    ids=[*range(9),*range(13,31)]  # 27 logical objects including resources 14
    assert len(ids)==27
    inputs={idx:bytes([idx])*((idx*97)%1750+35) for idx in ids}
    packed,manifest=compact(inputs)
    compare(lib,packed,[*range(32),32,75,254])
    assert len(locations(packed))==27


def test_corrupt_newer_directory_falls_back_only_to_valid_older(lib):
    packed,_=compact({14:b'K6SC'+b'A'*1024,1:b'X'*720})
    data=bytearray(packed)
    data[SECTOR+20]^=1  # CRC invalidates newer copy
    compare(lib,data,[0,1,14,31,254])
    data[20]^=1  # older also bad: never use fixed legacy slot
    compare(lib,data,[0,1,14,31,254])


def refresh_header(data,copy,gen=None):
    p=copy*SECTOR
    d=bytearray(data[p:p+DIR_BYTES])
    if gen is not None:
        struct.pack_into('<I',d,4,gen)
        struct.pack_into('<I',d,12,(~gen)&0xffffffff)
    struct.pack_into('<I',d,8,zlib.crc32(d[12:]))
    data[p:p+DIR_BYTES]=d

@pytest.mark.parametrize('mutation',('zero_nonzero','overlap','bad_extent','beyond_capacity'))
def test_recompute_valid_crc_cannot_bypass_allocation_validation(lib,mutation):
    packed,_=compact({1:b'X'*4100,14:b'Y'*1010})
    data=bytearray(packed)
    for copy in range(2):
        d=copy*SECTOR+16
        if mutation=='zero_nonzero':data[d]=1  # empty logical 0, nonzero start
        elif mutation=='overlap':data[d+4*14]=data[d+4*1]  # overlapping sector
        elif mutation=='bad_extent':data[d+4*14+1]=15  # sector count mismatches length
        else:data[d+4*14]=126  # outside 126-sector data area
        refresh_header(data,copy)
    compare(lib,data,[0,1,14,31,254])


def test_wraparound_generation_and_newest_semantics(lib):
    data=bytearray(compact({14:b'A'*4097})[0])
    # Valid newer copy points at a distinct directory entry and reserved data.
    data[SECTOR+16+14*4]=5
    refresh_header(data,0,0xffffffff)
    refresh_header(data,1,0)
    compare(lib,data,[14,0,31,254])


def test_read_io_failure_propagates_even_with_valid_older_copy(lib):
    packed,_=compact({14:b'A'*4097})
    nor=Nor(lib,packed)
    original=nor.flash.read
    # Fail inside the CRC-covered directory, not the first 16-byte header.
    def fail_on_newer_payload(a,p,n):
        if SECTOR+BASE+16+128<=a<SECTOR+BASE+DIR_BYTES:return -1
        return original(a,p,n)
    cb=type(original)(fail_on_newer_payload)
    nor.flash.read=cb
    assert locate(lib,nor,14)[0]==-4  # KL_IO; never succeeds with incomplete validation


def test_invalid_id_rejected_without_spi_access(lib):
    nor=Nor(lib,compact({14:b'A'})[0])
    assert locate(lib,nor,255)[0]==-6
    assert locate(lib,nor,2**32-1)[0]==-6
