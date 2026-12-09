"""Host-side K6 diagnostic protocol, CRC and address/read-only guard tests."""
import binascii
import io
import json
from pathlib import Path
import struct
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import k6_orange_dump as kd


def framed(kind, addr, data=b""):
    h=struct.pack('<cIH',kind,addr,len(data))+data
    return b'\xa5\x5a'+h+struct.pack('>H',binascii.crc_hqx(h,0))


class Radio:
    def __init__(self, replies):
        self.responses={k:b''.join(v) for k,v in replies.items()}
        self.incoming=bytearray()
        self.sent=[]
    def write(self, data):
        assert len(data)==1
        self.sent.append(data)
        self.incoming.extend(self.responses[data])
    def flush(self):pass
    def read(self, n):
        ret=self.incoming[:min(n,17)]
        del self.incoming[:len(ret)]
        return bytes(ret)


def make_radio(chip=0x4819):
    return Radio({
        b'T':[framed(b'B',0x8002000,b'flux k6 dumper 1'),framed(b'J',kd.JEDEC),framed(b'E',ord('T'))],
        b'I':[framed(b'I',chip),framed(b'E',ord('I'))],
    })


def test_identity_three_reads():
    radio=make_radio()
    assert kd.identify(radio)=={
        'banner':'flux k6 dumper 1','rf_id':'0x4819','spi_jedec':'0x154020'
    }
    assert radio.sent==[b'T',b'I',b'I',b'I']


def test_identity_refuses_unverified_chip():
    with pytest.raises(ValueError,match='unknown RF'):
        kd.identify(make_radio(0xFFFF))


def test_crc_refused():
    raw=bytearray(framed(b'I',0x4819))
    raw[-2]^=1
    radio=Radio({b'I':[raw]})
    with pytest.raises(ValueError,match='CRC'):
        kd.query(radio,b'I')


@pytest.mark.parametrize('command,start,total',[
    (b'F',kd.MCU_START,1024),
    (b'S',0,1024),
])
def test_dump_region_checks_hash_addresses(command,start,total,tmp_path):
    data=bytes(range(256))*4
    replies=[framed(command,start+i,data[i:i+256]) for i in range(0,total,256)]
    if command==b'S':replies.insert(0,framed(b'J',kd.JEDEC))
    replies.append(framed(b'E',command[0]))
    radio=Radio({command:replies})
    path=tmp_path/'dump.bin'
    meta=kd.dump_region(radio,command,start,total,path)
    assert meta['bytes']==total and path.read_bytes()==data
    assert radio.sent==[command]


def test_wrong_address_refused(tmp_path):
    radio=Radio({b'F':[framed(b'F',kd.MCU_START+256,b'\x12'*256)]})
    with pytest.raises(ValueError,match='unexpected block'):
        kd.dump_region(radio,b'F',kd.MCU_START,256,tmp_path/'mcu.bin')
