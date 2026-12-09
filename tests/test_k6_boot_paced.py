"""The spare AIOC's paced K6 update must be wire-compatible and opt-in."""
import binascii
import hashlib
from pathlib import Path
import struct
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import k6_boot_paced as kb


class Fake:
    def __init__(self):
        self.blocks=[]
        self.flushed=0
    def write(self,x):
        self.blocks.append(bytes(x))
        return len(x)
    def flush(self):
        self.flushed+=1


def test_paced_package_wire_matches_canonical_crc():
    image=(ROOT/'radios/k6/dumper/build/dumper.bin').read_bytes()
    h=hashlib.sha256(image).hexdigest()
    page=kb.validate(image,h)
    f=kb.frame(3,0,page)
    assert len(f)==1032 and f[0]==0xAA and f[-1]==0xEF
    assert int.from_bytes(f[-3:-1],"big")==binascii.crc_hqx(f[1:-3],0)
    spy=Fake()
    sleeps=[]
    kb.send_paced(spy,f,sleep=sleeps.append)
    assert b''.join(spy.blocks)==f and max(map(len,spy.blocks))<=32
    assert len(sleeps)==len(spy.blocks)-1
    assert set(sleeps)=={0.0005}
    assert spy.flushed==1


def test_vectors_and_sha_gate():
    image=(ROOT/'radios/k6/dumper/build/dumper.bin').read_bytes()
    with pytest.raises(ValueError,match='sha256'):
        kb.validate(image,'0'*64)
    wrong=bytearray(image)
    struct.pack_into('<I',wrong,4,0x08001009)
    with pytest.raises(ValueError,match='vectors'):
        kb.validate(wrong,hashlib.sha256(wrong).hexdigest())
    with pytest.raises(ValueError,match='exactly one'):
        kb.validate(image+b'\xff'*200,hashlib.sha256(image+b'\xff'*200).hexdigest())
