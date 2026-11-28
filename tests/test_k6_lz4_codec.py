"""Upstream LZ4 block codec backport; no library-format assumptions."""
import ctypes
from pathlib import Path
import random
import shutil
import subprocess
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from modem import lz4

@pytest.fixture(scope='module')
def decode(tmp_path_factory):
    cc=shutil.which('cc')
    if not cc: pytest.skip('native C compiler unavailable')
    lib=tmp_path_factory.mktemp('lz4')/'lz4.so'
    subprocess.run([cc,'-shared','-fPIC','-O2',str(ROOT/'c/common/lz4d.c'),'-o',str(lib)],check=True)
    fn=ctypes.CDLL(str(lib)).lz4d
    fn.argtypes=[ctypes.c_void_p,ctypes.c_uint,ctypes.c_void_p,ctypes.c_uint]
    fn.restype=ctypes.c_int
    def call(block,cap):
        inp=ctypes.create_string_buffer(block)
        out=(ctypes.c_ubyte*(cap+32))(*([0xa5]*(cap+32)))
        r=fn(inp,len(block),ctypes.byref(out,16),cap)
        assert bytes(out[:16])==bytes([0xa5])*16
        assert bytes(out[16+cap:])==bytes([0xa5])*16
        return r,bytes(out[16:16+cap])
    return call

def samples():
    rng=random.Random(7)
    return [b'',b'a',b'abcd'*3,bytes(4000),bytes(rng.randrange(256) for _ in range(3000)),bytes(rng.choice(b'ab') for _ in range(5000)),b'hello world '*300]

@pytest.mark.parametrize('raw',samples())
def test_codec_roundtrip(raw,decode):
    packed=lz4.compress(raw)
    assert lz4.decompress(packed,len(raw))==raw
    assert decode(packed,len(raw))==(len(raw),raw)
    if raw:
        assert decode(packed,len(raw)-1)[0]==-1

@pytest.mark.parametrize('block',[b'',b'\x0f\x00\x00',b'\x1fA\x05\x00',b'\xf0'+b'\xff'*20,b'\x1fA\x01\x00'+b'\xff'*4+b'\x00'])
def test_malformed_bounds(block,decode):
    assert decode(block,100)[0]==-1

def test_random_malformed_matches_python(decode):
    rng=random.Random(123)
    for _ in range(1000):
        block=bytes(rng.randrange(256) for _ in range(rng.randrange(1,64)))
        cap=rng.randrange(0,128)
        out,_,ok=lz4._decode(block,cap)
        r,data=decode(block,cap)
        assert r==(len(out) if ok else -1)
        assert data[:len(out)]==bytes(out)
