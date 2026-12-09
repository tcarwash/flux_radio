"""Bench flashing is locked to approved FD6818 artifact, thirteen sequence frames."""
import binascii
import hashlib
from pathlib import Path
import struct
import sys
import pytest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
import k6_fd6818_bench_flash as bf

def test_thirteen_paced_pages():
    image=bf.verified_image()
    assert bf.check_backups()
    frames=bf.pages(image)
    assert len(frames)==13
    for seq,packet in frames:
        assert packet[:5] == bytes([0xaa,0x03,seq,0x04,0x00])
        assert len(packet)==1032 and packet[-1]==0xef
        assert int.from_bytes(packet[-3:-1],"big")==binascii.crc_hqx(packet[1:-3],0)
        assert packet[5:1029] == image[seq*1024:(seq+1)*1024].ljust(1024,b"\x00")
    assert b''.join(x[1][5:1029] for x in frames)[:len(image)] == image

def test_malformed_fourteenth_page_refused():
    with pytest.raises(ValueError,match="thirteen"):
        bf.pages(b"z"*14336)

def test_hash_and_vectors_stable():
    image=bf.verified_image()
    msp, reset=struct.unpack_from("<II",image)
    assert msp==0x20005560
    assert reset==0x080020b5
    assert hashlib.sha256(image).hexdigest() == bf.EXPECTED_SHA
