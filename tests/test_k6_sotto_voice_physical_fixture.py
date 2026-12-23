"""Provenance and fail-closed replay of actual GP0 popcount groups."""
from pathlib import Path
import hashlib
import json
import numpy as np
import pytest
from tools.k6_sotto_voice_physical_fixture import (
    prepare_crc_verified_iq,repeated_verified_popcounts)


def example(tmp_path):
    raw=bytes([n%65 for n in range(4096)])
    p=tmp_path/'original.raw';p.write_bytes(raw)
    meta=dict(schema=1,source_iq='/private/iq.c64',source_iq_sha256='f'*64,
              sample_index_start=0,sample_index_end_exclusive=4096,
              exact_source_groups=True,verified_full_crc_packets=86,
              source_groups_sha256=hashlib.sha256(raw).hexdigest(),source_groups=4096,
              replay_repeats_real_short_capture=True,no_live_audio_or_rf_replay_claim=True,
              original_capture_only=True,no_missing_samples_invented=True)
    m=tmp_path/'original.provenance.json';m.write_text(json.dumps(meta))
    return p,m,raw,meta


def test_repeated_4096_original_counts_keep_exact_byte_order(tmp_path):
    p,m,raw,meta=example(tmp_path)
    groups,evidence=repeated_verified_popcounts(p,m,1025)
    assert len(groups)==1025*8
    assert groups[:4096]==raw and groups[4096:8192]==raw
    assert groups[8192:]==raw[:8]
    assert evidence['sha256']==hashlib.sha256(raw).hexdigest()
    assert evidence['original_capture_repeated']
    assert evidence['continuous_physical_speech'] is False
    assert evidence['modeled_gpio_bits_not_original_dma_bits']

@pytest.mark.parametrize('field,value',[
    ('schema',2),('source_groups',4048),('sample_index_start',48),
    ('sample_index_end_exclusive',4048),('verified_full_crc_packets',85),
    ('exact_source_groups',False),('replay_repeats_real_short_capture',False),
    ('no_live_audio_or_rf_replay_claim',False),
    ('original_capture_only',False),('no_missing_samples_invented',False),
])
def test_refuse_nonoriginal_or_partial_source(tmp_path,field,value):
    p,m,raw,meta=example(tmp_path)
    meta[field]=value;m.write_text(json.dumps(meta))
    with pytest.raises(ValueError,match='provenance'):
        repeated_verified_popcounts(p,m,512)


def test_refuse_changed_source_and_invalid_counts(tmp_path):
    p,m,raw,meta=example(tmp_path)
    p.write_bytes(raw[:-1]+b'\x01')
    with pytest.raises(ValueError,match='checksum'):
        repeated_verified_popcounts(p,m,512)
    p.write_bytes(raw[:-1]+b'\xff')
    with pytest.raises(ValueError,match='0..64'):
        repeated_verified_popcounts(p,m,512)
    p.write_bytes(raw[:-1])
    with pytest.raises(ValueError,match='unexpected length'):
        repeated_verified_popcounts(p,m,512)
    for halves in (0,240001):
        with pytest.raises(ValueError,match='Unbounded'):
            repeated_verified_popcounts(p,m,halves)


def test_export_no_recovery_from_incomplete_iq(monkeypatch,tmp_path):
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
    import tools.k6_gp0_pga_aioc_compare as mod
    captured=[]
    def incomplete(path,*,allow_recovery):
        captured.append((path,allow_recovery))
        return dict(strict_complete=False,crc_unique_frames=85),np.arange(4048),np.zeros(4048)
    monkeypatch.setattr(mod,'extract',incomplete)
    with pytest.raises(ValueError,match='Incomplete RF-CRC'):
        prepare_crc_verified_iq(tmp_path/'input.c64',tmp_path/'staged')
    assert captured==[(tmp_path/'input.c64',False)]
    assert not (tmp_path/'staged.raw').exists()


def test_export_checksum_and_no_overwrite(monkeypatch,tmp_path):
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
    import tools.k6_gp0_pga_aioc_compare as mod
    raw=bytes([n%65 for n in range(4096)])
    def intact(path,*,allow_recovery):
        assert not allow_recovery
        return (dict(strict_complete=True,crc_unique_frames=86,
                    iq_sha256='d'*64,raw_sha256=hashlib.sha256(raw).hexdigest()),
                    np.arange(4096),np.frombuffer(raw,dtype=np.uint8).astype(float))
    monkeypatch.setattr(mod,'extract',intact)
    prefix=tmp_path/'prefix'
    info=prepare_crc_verified_iq(tmp_path/'input.c64',prefix)
    assert info['verified_full_crc_packets']==86
    assert prefix.with_suffix('.raw').read_bytes()==raw
    assert repeated_verified_popcounts(prefix.with_suffix('.raw'),prefix.with_suffix('.provenance.json'),512)[0]==raw
    with pytest.raises(FileExistsError,match='overwrite'):
        prepare_crc_verified_iq(tmp_path/'input.c64',prefix)


def test_explicit_contiguous_partial_has_no_gap_filling(monkeypatch,tmp_path):
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
    import tools.k6_gp0_pga_aioc_compare as mod
    # One original 48-group missing RF frame; retain only the longest run.
    idx=np.r_[np.arange(0,1440),np.arange(1488,4096)]
    counts=(idx%65).astype(float)
    assert len(idx)==4048
    def partial(path,*,allow_recovery):
        assert not allow_recovery
        return dict(strict_complete=False,crc_unique_frames=85,iq_sha256='c'*64),idx,counts
    monkeypatch.setattr(mod,'extract',partial)
    prefix=tmp_path/'pga12-2800'
    with pytest.raises(ValueError,match='Incomplete RF-CRC'):
        prepare_crc_verified_iq(tmp_path/'source.c64',prefix)
    info=prepare_crc_verified_iq(tmp_path/'source.c64',prefix,allow_contiguous=True)
    assert info['verified_full_crc_packets'] is None
    assert info['original_crc_valid_frames']==85
    assert info['original_capture_complete'] is False
    assert info['sample_index_start']==1488
    assert info['sample_index_end_exclusive']==4096
    assert info['source_groups']==2608
    result,source=repeated_verified_popcounts(prefix.with_suffix('.raw'),
                          prefix.with_suffix('.provenance.json'),512)
    assert source['original_capture_complete'] is False
    assert source['original_groups']==2608
    assert source['verified_crc_frames']==85
    assert result[:2608]==(idx[1440:]%65).astype('u1').tobytes()
    assert result[2608:]==result[:1488]


def test_contiguous_partial_rejects_short_islands(monkeypatch,tmp_path):
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
    import tools.k6_gp0_pga_aioc_compare as mod
    # Two individual islands <2000; no fabrication of 2000+ continuous groups.
    idx=np.r_[np.arange(0,1950),np.arange(2048,3998)]
    def partial(path,*,allow_recovery):
        return dict(strict_complete=False,crc_unique_frames=85,iq_sha256='f'*64),idx,(idx%65).astype(float)
    monkeypatch.setattr(mod,'extract',partial)
    with pytest.raises(ValueError,match='No >=2000'):
        prepare_crc_verified_iq(tmp_path/'source.c64',tmp_path/'partial',allow_contiguous=True)
    assert not (tmp_path/'partial.raw').exists()
