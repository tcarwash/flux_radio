"""Offline-only GP0 PGA RF-clock calibration and CRC accounting tests."""
from pathlib import Path
import numpy as np
import pytest
from tools.k6_gp0_pga_aioc_compare import (fit,measure,report,rescue_missing,require)


def tone(fs:int=93000,noise_std=.65, amplitude=2.0, seed=734):
    rng=np.random.default_rng(seed)
    indices=np.arange(4096,dtype=np.int32)
    raw=32.0+amplitude*np.sin(2*np.pi*500.0*indices/fs)+rng.normal(0,noise_std,size=len(indices))
    return indices,raw


def test_fit_recovers_true_sine_and_raw_group_rate():
    x,y=tone()
    recovered=measure(x,y)
    assert abs(recovered['raw_inferred_gp0_groups_hz']-93000)<450
    assert abs(recovered['peak_tone_counts']-2.0)<.1
    assert .55<recovered['residual_rms_counts']<.75
    assert recovered['coherent_tone_snr_db']>6


def test_sample_positions_exclude_holes_no_fabrication():
    x,y=tone()
    keep=(x<48*28)|(x>=48*29)
    one=measure(x[keep],y[keep])
    assert abs(one['raw_inferred_gp0_groups_hz']-93000)<450
    assert len(x[keep])==4048


def test_report_uses_exact_common_indices_across_pga_runs(monkeypatch):
    import tools.k6_gp0_pga_aioc_compare as mod
    x,y=tone()
    valid={
        0:(x[(x<48*28)|(x>=48*29)],y[(x<48*28)|(x>=48*29)]),
        9:(x[(x<48*35)|(x>=48*36)],y[(x<48*35)|(x>=48*36)]*1.01),
        12:(x,y*1.02),
    }
    original_data={code:{
        'crc_unique_frames':len(i)//48,
        'missing_sequences':[],
        'genuine_raw_samples':len(i),
        'strict_complete':False
    } for code,(i,v) in valid.items()}
    def fake_extract(path,*,allow_recovery):
        code=int(Path(path).name)
        return dict(original_data[code]),*valid[code]
    monkeypatch.setattr(mod,'extract',fake_extract)
    result=report({0:Path('0'),9:Path('9'),12:Path('12')},recover=False)
    assert result['no_missing_samples_fabricated']
    assert result['using_common_source_indices_count']==4096-96
    assert all(row['common_source_samples']==4096-96 for row in result['results'].values())


def test_no_source_present_must_refuse():
    with pytest.raises(ValueError,match='Need PGA0 baseline'):
        import tools.k6_gp0_pga_aioc_compare as mod
        mod.report({},recover=False)


def test_invalid_physical_capture_file_rejected(tmp_path):
    import tools.k6_gp0_pga_aioc_compare as mod
    with pytest.raises(ValueError,match='safe physical capture size'):
        mod.extract(tmp_path/'missing.c64',allow_recovery=True)


def test_rescue_never_invents_missing_frames():
    assert rescue_missing(np.zeros(1024,dtype=np.complex64),{42},[],(0x1234,440))=={}


def test_assertions_stop_on_unqualified_conditions():
    with pytest.raises(ValueError,match='qualification'):
        require(False,'qualification not satisfied')
