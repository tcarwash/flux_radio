"""On-radio categories: versioned metadata, stale slot safety, nav simulation."""
import dataclasses
import struct
import zlib

import pytest
from sim.k6emu.memory_groups import (CHANNEL_BYTES,Directory,Membership,Navigator,
                                      occupied,fingerprint,HEAD)


def fakebank():
    bank=bytearray(b'\xff' * (1000*CHANNEL_BYTES))
    for i, hz in ((0,146520000),(2,144390000),(25,162550000),(999,446000000)):
        channel=bytearray(b'\x00'*32)
        struct.pack_into('<I',channel,0,hz)
        channel[20:25]=f'CH{i:03}'.encode('ascii')
        bank[i*32:(i+1)*32]=channel
    return bytes(bank)


def test_group_metadata_roundtrip_and_vfo_navigation():
    bank=fakebank()
    original=dict(enumerate([bank[i*32:(i+1)*32] for i in range(1000)]))
    directory=Directory.from_bank(bank,{0:'LOCAL',2:'PACKET',25:'WX',999:'LOCAL'})
    assert Directory.decode(directory.encode())==directory
    assert len(directory.encode())<4096
    assert directory.apply(bank)==({0:'LOCAL',2:'PACKET',25:'WX',999:'LOCAL'},())
    nav=Navigator(bank,Directory.decode(directory.encode()))
    assert nav.visible()==(0,2,25,999)
    nav.choose('LOCAL')
    assert nav.visible()==(0,999)
    assert [nav.next() for _ in range(3)]==[0,999,0]
    assert nav.next(-1)==999
    assert nav.scan()==(0,999)
    assert nav.scan(skip=lambda slot,rec:slot==999)==(0,)
    nav.choose('PACKET')
    assert nav.visible()==(2,)
    assert nav.next()==2
    nav.choose(None)
    assert nav.visible()==(0,2,25,999)
    assert bank==fakebank(), 'category metadata never changes channel bytes'


def test_slot_reuse_fingerprint_fails_closed():
    bank=fakebank()
    directory=Directory.from_bank(bank,{2:'PACKET',25:'WX'})
    newer=bytearray(bank)
    newer[2*32] ^= 1
    newer[25*32:26*32]=b'\xff'*32
    labels,stale=directory.apply(bytes(newer))
    assert labels=={} and stale==(2,25)
    nav=Navigator(bytes(newer),directory)
    nav.choose('PACKET')
    assert nav.visible()==()
    assert nav.next() is None
    assert nav.scan()==()


def test_reject_bad_version_crc_duplicate_and_truncation():
    bank=fakebank()
    d=Directory.from_bank(bank,{2:'PACKET',0:'LOCAL'})
    raw=d.encode()
    with pytest.raises(ValueError,match='CRC'):
        Directory.decode(raw[:-1]+bytes([raw[-1]^1]))
    with pytest.raises(ValueError,match='unknown'):
        Directory.decode(raw[:4]+b'\x02'+raw[5:])
    with pytest.raises(ValueError):
        Directory.decode(raw[:-1])
    with pytest.raises(ValueError,match='duplicate'):
        Directory(('A',),(Membership(2,1,0),Membership(2,1,0)))
    with pytest.raises(ValueError,match='group name'):
        Directory(('spaced lower',),())
    with pytest.raises(ValueError,match='empty channel'):
        Directory.from_bank(bank,{3:'NOAA'})
    with pytest.raises(ValueError,match='invalid channel slot'):
        Directory.from_bank(bank,{1000:'LOCAL'})
    with pytest.raises(ValueError,match='expected exactly'):
        Navigator(bank[:-32])


def test_largest_metadata_fits_independent_spi_object_and_has_no_radio_side_effect():
    raw=bytes(range(32))
    bank=raw*1000
    directory=Directory.from_bank(bank,{i:f'GROUP{i%32:02d}' for i in range(1000)})
    coded=directory.encode()
    assert len(coded)<16384
    assert Directory.decode(coded).apply(bank)[1]==()
    nav=Navigator(bank,directory)
    nav.choose('GROUP00')
    assert nav.next()==0
    assert len(nav.scan())==32
