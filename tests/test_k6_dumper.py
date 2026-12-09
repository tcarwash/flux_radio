"""Execute the actual Cortex-M0 dumper, not a host-side rewrite."""
import binascii
import io
from pathlib import Path
import struct
import subprocess
import sys

import pytest

from sim.k6emu.__main__ import K6Board, FLASH_BASE, APP_BASE, SPI1

ROOT=Path(__file__).resolve().parents[1]
D=ROOT/'radios/k6/dumper'

@pytest.fixture(scope='module')
def image():
    subprocess.run(['make','-C',str(D)],check=True)
    p=D/'build/dumper.bin'
    data=p.read_bytes()
    sp,pc=struct.unpack_from('<II',data)
    assert 8<len(data)<=1024
    assert sp==0x20004028
    assert pc&1 and APP_BASE <= pc&~1 < APP_BASE+len(data)
    return p

def frames(buf):
    pos=0
    out=[]
    while pos+11<=len(buf):
        assert buf[pos:pos+2]==b'\xa5\x5a'
        t,addr,n=struct.unpack_from('<cIH',buf,pos+2)
        assert n<=256
        end=pos+11+n
        if end>len(buf): break
        assert binascii.crc_hqx(buf[pos+2:end-2],0)==int.from_bytes(buf[end-2:end],'big')
        out.append((t,addr,bytes(buf[pos+9:end-2])))
        pos=end
    return out

@pytest.mark.parametrize('chip',[0x4819,0x4829])
def test_dumper_read_only(image,chip,monkeypatch):
    monkeypatch.setattr(sys,'stdout',io.TextIOWrapper(io.BytesIO()))
    b=K6Board(image,collect_mmio=False)
    b.fd_regs[0]=chip
    b.run(100000)
    f=frames(b.uart_tx)
    assert f[0][0]==b'B' and f[0][2]==b'flux k6 dumper 1'
    assert (b'J',0x154020,b'') in f
    assert (b'E',ord('T'),b'') in f
    b.inject_uart_rx(b'I')
    b.run(100000)
    assert (b'I',chip,b'') in frames(b.uart_tx)
    assert not b.fd_writes and not b.flash_wel
    # First internal flash frame; no need to run millions of instructions
    # for all remaining data in this focused test.
    pattern=bytes(range(256))
    b.uc.mem_write(FLASH_BASE,pattern)
    b.inject_uart_rx(b'F')
    b.run(80000)
    assert (b'F',FLASH_BASE,pattern) in frames(b.uart_tx)
    assert not b.fault
    assert not b.fd_writes
    assert not b.flash_wel

def test_nor_read_only(image,monkeypatch):
    monkeypatch.setattr(sys,'stdout',io.TextIOWrapper(io.BytesIO()))
    b=K6Board(image,collect_mmio=False)
    data=bytes(range(256))
    b.flash_data[:256]=data
    original=bytes(b.flash_data)
    commands=[]
    old=b._flash_transfer
    def trace(byte):
        if b.flash_command is None:
            commands.append(byte)
        return old(byte)
    b._flash_transfer=trace
    b.run(100000)
    b.inject_uart_rx(b'S')
    b.run(180000)
    assert (b'S',0,data) in frames(b.uart_tx)
    assert commands==[0xab,0x9f,0xab,0x9f,0x03]
    assert bytes(b.flash_data)==original
    assert not b.flash_wel and not b.fd_writes
    assert not b.fault
