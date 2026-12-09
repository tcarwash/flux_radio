"""Verify full Flux FD6818 flashing protocol without opening physical AIOC."""
import binascii
from pathlib import Path
import sys
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import k6_fd6818_full_flash as flash


def test_preflight_and_97_framed_pages():
    if not flash.IMAGE.is_file():
        pytest.skip('historic 98764-byte immutable candidate not staged in this worktree')
    image,frames,receipt=flash.prepare()
    assert len(image)==98764 and len(frames)==97
    assert receipt['hardware_flash_allowed'] is False
    assert frames[0][2]==0 and frames[-1][2]==96
    for index,payload in enumerate(frames):
        assert payload[:2]==b'\xaa\x03' and payload[-1]==0xef
        assert payload[2]==index and payload[3:5]==b'\x04\x00'
        assert len(payload)==1032
        assert int.from_bytes(payload[-3:-1],'big')==binascii.crc_hqx(payload[1:-3],0)
        assert payload[5:1029]==image[index*1024:(index+1)*1024].ljust(1024,b'\x00')
    assert b''.join(p[5:1029] for p in frames)[:len(image)]==image


class FakeActivePort:
    def __init__(self): self.writes=[]
    def read(self,n): return b'RX 162550000 -99\n'
    def write(self,x): self.writes.append(x);return len(x)


def test_active_firmware_refused_without_any_write(monkeypatch):
    monkeypatch.setattr(flash.time,'sleep',lambda _:None)
    port=FakeActivePort()
    with pytest.raises(RuntimeError,match='not in UPDATE mode'):
        flash.transfer(port,[b'dummy frame'])
    assert port.writes==[]


def test_unknown_sha_or_modified_receipt_refused(monkeypatch,tmp_path):
    # Validate the flasher refuses a changed image even when the original
    # immutable candidate is not installed in this isolated Git worktree.
    bad=tmp_path/'changed.bin'
    bad.write_bytes(b'not the immutable candidate')
    monkeypatch.setattr(flash,'IMAGE',bad)
    monkeypatch.setattr(flash,'EXPECTED_SHA','0'*64)
    with pytest.raises(ValueError,match='binary changed'):
        flash.prepare()
