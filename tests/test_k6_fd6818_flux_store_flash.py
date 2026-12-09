"""Offline pin checks for actual original K6 KUL2 bench deployment."""
import binascii,sys
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import k6_fd6818_flux_store_flash as f
from k6_fd6818_full_flash import transfer


def test_fixed_candidate_and_all_framed_pages():
    image,frames,receipt=f.prepare()
    assert len(image)==110900 and len(frames)==109
    assert f.EXPECTED_SHA==receipt['image_sha256']
    assert receipt['external_nor_write_range']==['0x110000','0x190000']
    assert receipt['tx_allowed'] is False and receipt['calibration_writes_allowed'] is False
    for idx,pkt in enumerate(frames):
        assert pkt[:2]==b'\xaa\x03' and pkt[2]==idx and pkt[3:5]==b'\x04\0'
        assert len(pkt)==1032 and pkt[-1]==0xef
        assert int.from_bytes(pkt[-3:-1],'big')==binascii.crc_hqx(pkt[1:-3],0)
        assert pkt[5:1029]==image[idx*1024:(idx+1)*1024].ljust(1024,b'\0')
    assert b''.join(x[5:1029] for x in frames)[:len(image)]==image


def test_fails_closed_on_changed_candidate(monkeypatch):
    monkeypatch.setattr(f,'EXPECTED_SHA','0'*64)
    with pytest.raises(ValueError,match='checksum'):
        f.prepare()


def test_no_write_if_radio_still_streaming(monkeypatch):
    import k6_fd6818_full_flash
    monkeypatch.setattr(k6_fd6818_full_flash.time,'sleep',lambda _ :None)
    class Radio:
        writes=[]
        def read(self,n): return b'K6 CB live\n'
        def write(self,data): self.writes.append(data);return len(data)
    r=Radio()
    with pytest.raises(RuntimeError,match='not in UPDATE mode'):transfer(r,[b'abc'])
    assert r.writes==[]
