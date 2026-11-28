"""Cross-compile C K6T v6-v9 parser and compare with existing Rust validator.

Runs offline on local byte arrays. C accepts no unverified theme for which
the Rust reference rejects; byte-for-byte fields must match upon acceptance.
"""
from __future__ import annotations
import ctypes as C
from pathlib import Path
import random
import shutil
import struct
import subprocess
import sys
import zlib

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"tools")]
from k6_theme_package import pack,migrate
from k6_feature_packs import THEME_EDITOR_PRESETS

SHIM=r'''
#include <stdint.h>
#include <stddef.h>
uint32_t k6_crc32(uint32_t crc,const uint8_t *p,size_t n) {
  unsigned i,k;
  crc=~crc;
  for(i=0;i<n;i++) {
    crc ^= p[i];
    for(k=0;k<8;k++)
      crc=(crc>>1)^(0xEDB88320u & (0u-(crc&1u)));
  }
  return ~crc;
}
'''

class Layer(C.Structure):
    _fields_=[('kind',C.c_uint8),('offset',C.c_uint16),('len',C.c_uint16)]

class Theme(C.Structure):
    _fields_=[
        ('flags',C.c_uint8),('font',C.c_uint8),('inset',C.c_uint8),
        ('meter',C.c_uint8),('splash',C.c_uint8),
        ('logo_offset',C.c_uint16),('name_offset',C.c_uint16),
        ('name_len',C.c_uint8),('marker',C.c_uint8*8),
        ('meter_offset',C.c_uint16),('battery_offset',C.c_uint16),
        ('layers',Layer*3),('flat_offset',C.c_uint16),
        ('separate_names',C.c_uint8),('font_offset',C.c_uint16)
    ]

RUST=r'''
#[path="THEME_SOURCE"] mod theme_reader;
use std::io::{self,Read};
fn main(){
  let mut data=Vec::new();io::stdin().read_to_end(&mut data).unwrap();
  let mut cb=|at:u16,out:&mut [u8]| {
    let start=at as usize;let end=start.saturating_add(out.len());
    if end>data.len(){return false;}
    out.copy_from_slice(&data[start..end]);true
  };
  let Some(t)=theme_reader::open(&mut cb)else{println!("0");return;};
  print!("1 {} {} {} {} {} {} {} {} {} {} {} {} {} {}",
    t.flags,t.font,t.inset,t.meter,t.splash,t.logo_offset,
    t.name_offset,t.name_len,t.meter_offset,t.battery_offset,
    t.flat_offset,t.separate_names as u8,t.font_offset,
    t.marker.iter().fold(0u64,|acc,&x|(acc<<8)|(x as u64)));
  for l in t.layers.iter(){print!(" {} {} {}",l.kind,l.offset,l.len);}
  println!();
}
'''

@pytest.fixture(scope="module")
def binaries(tmp_path_factory):
    cc=shutil.which("cc")
    rustc=shutil.which("rustc")
    if not cc or not rustc:pytest.skip("cc or rustc absent")
    tmp=tmp_path_factory.mktemp("theme_parity")
    shim=tmp/"crc.c";shim.write_text(SHIM)
    lib=tmp/"reader.so"
    subprocess.run([cc,"-std=c11","-O2","-Wall","-Wextra","-Werror",
                    "-shared","-fPIC",str(ROOT/"c/k6/mod/k6_theme_parser.c"),
                    str(shim),"-o",str(lib)],
                   check=True,capture_output=True,timeout=25)
    rust=tmp/"read.rs"
    rust.write_text(RUST.replace("THEME_SOURCE",str(ROOT/"firmware/k6-aura/theme-reader.rs")))
    rustbin=tmp/"read_rust"
    subprocess.run([rustc,"--edition=2021","-A","dead_code",str(rust),
                    "-C","opt-level=2","-o",str(rustbin)],check=True,
                   capture_output=True,timeout=45)
    c=C.CDLL(str(lib))
    callback=C.CFUNCTYPE(C.c_int,C.c_void_p,C.c_uint16,C.POINTER(C.c_uint8),C.c_uint16)
    c.k6theme_open.argtypes=[callback,C.c_void_p,C.POINTER(Theme)]
    c.k6theme_open.restype=C.c_int
    assert C.sizeof(Theme)==48
    return c,callback,rustbin


def fields(blob,binaries):
    c,callback,rustbin=binaries
    def read(_ctx,off,buf,n):
        if off+n>len(blob):return 0
        if n:C.memmove(buf,blob[off:off+n],n)
        return 1
    cb=callback(read)
    out=Theme()
    accepted=c.k6theme_open(cb,None,C.byref(out))
    rc=subprocess.run([str(rustbin)],input=blob,capture_output=True,timeout=4)
    assert rc.returncode==0,rc.stderr
    rust=tuple(int(x) for x in rc.stdout.decode().split())
    if not accepted:return (0,),rust
    values=(
        1,out.flags,out.font,out.inset,out.meter,out.splash,
        out.logo_offset,out.name_offset,out.name_len,out.meter_offset,
        out.battery_offset,out.flat_offset,out.separate_names,out.font_offset,
        int.from_bytes(bytes(out.marker),"big"),
        *[n for l in out.layers for n in (l.kind,l.offset,l.len)]
    )
    return values,rust


def test_reference_c_and_rust_valid_theme_equivalence(binaries):
    samples=[]
    for name in sorted(THEME_EDITOR_PRESETS)[:16]:
        try:samples.append(pack(name,name="Designer Probe"))
        except (ValueError,KeyError):continue
    samples.extend([
        pack("custom-11-0000000000000000"),
        pack("custom-11-0000000000000000",name="My K6 Theme"),
    ])
    assert samples
    for blob in samples:
        actual,reference=fields(blob,binaries)
        assert reference[0]==1,(len(blob),reference)
        assert actual==reference,(len(blob),actual,reference)


def test_reference_c_and_rust_malformed_theme_equivalence(binaries):
    originals=[pack("custom-11-0000000000000000",name="Sample Theme")]
    names=sorted(THEME_EDITOR_PRESETS)
    for name in names[:5]:
        try: originals.append(pack(name,name="Sample Theme"))
        except ValueError:continue
    rng=random.Random(20261128)
    cases=[b"",b"K6T\x09",b"K6T"+b"\xff"*30]
    for original in originals:
        cases.extend([original[:n] for n in (0,1,8,11,12,20,len(original)-1)])
        for _ in range(60):
            blob=bytearray(original)
            idx=rng.randrange(len(blob))
            blob[idx]^=rng.randrange(1,256)
            if rng.random()<0.45 and len(blob)>=12:
                struct.pack_into("<I",blob,8,zlib.crc32(blob[12:]))
            cases.append(bytes(blob))
    assert len(cases)>150
    for blob in cases:
        actual,reference=fields(blob,binaries)
        assert actual==reference,(len(blob),actual,reference)
