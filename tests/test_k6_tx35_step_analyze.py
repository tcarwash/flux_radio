"""Synthetic first-step IQ witness; never uses an RF device or radio."""
from pathlib import Path
import json
import hashlib
import sys

import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from k6_tx35_step_analyze import analyze

FS=1024000

def make(tmp_path, *, attenuation=.5, phase_deg=0.,agc_disabled=True):
    n=2*FS
    a=np.arange(n)
    rng=np.random.default_rng(283)
    real=6e-1*np.ones(n)
    pulse={
       'off_before':[100000,150000],
       'baseline':[250000,320000],
       'down':[510000,580000],
       'restored':[740000,810000],
       'off_after':[1100000,1150000],
    }
    real[:200000]=0
    real[400000:700000]=.6*attenuation
    real[1000000:]=0
    phase=np.zeros(n)
    phase[400000:700000]=np.deg2rad(phase_deg)
    # Carrier 277k below center, amp ~20 ADC counts.
    z=20*real*np.exp(1j*(2*np.pi*(-277000)*a/FS+phase))
    z+=rng.normal(0,1,n)+1j*rng.normal(0,1,n)
    raw=np.empty(2*n,dtype=np.uint8)
    raw[::2]=np.clip(np.rint(z.real+127.5),0,255).astype(np.uint8)
    raw[1::2]=np.clip(np.rint(z.imag+127.5),0,255).astype(np.uint8)
    p=tmp_path/'test.raw';raw.tofile(p)
    m=tmp_path/'test.json'
    doc=dict(schema=1,source_kind='synthetic',nominal_tx_hz=446000000,
      capture=dict(sample_rate_hz=FS,center_hz=446250000,
          agc_disabled=agc_disabled,gain_tenth_db=0,
          raw_iq_u8=p.name,sha256=hashlib.sha256(raw).hexdigest()),
      windows_samples=pulse)
    m.write_text(json.dumps(doc))
    return m


def test_offline_detects_amplitude_and_phase_step(tmp_path):
    m=make(tmp_path,attenuation=.5,phase_deg=20.)
    result=analyze(m)
    assert result['receiver_contrast_measurable'],result
    assert -6.8<result['down_amplitude_relative_db']<-5.3,result
    assert abs(result['restored_amplitude_relative_db'])<.3,result
    assert 15<result['down_carrier_phase_relative_deg']<25,result
    assert abs(result['restored_carrier_phase_relative_deg'])<4,result
    assert result['physical_rf_independently_verified'] is False


def test_bad_hash_agc_and_overlapping_windows_rejected(tmp_path):
    m=make(tmp_path)
    doc=json.loads(m.read_text());doc['capture']['sha256']='00'*32
    m.write_text(json.dumps(doc))
    with pytest.raises(ValueError,match='SHA256'):analyze(m)
    doc['capture']['sha256']=hashlib.sha256((tmp_path/'test.raw').read_bytes()).hexdigest()
    doc['capture']['agc_disabled']=False
    m.write_text(json.dumps(doc))
    with pytest.raises(ValueError,match='AGC'):analyze(m)
    doc['capture']['agc_disabled']=True
    doc['windows_samples']['down']=doc['windows_samples']['baseline']
    m.write_text(json.dumps(doc))
    with pytest.raises(ValueError,match='overlapping'):analyze(m)


def test_declared_physical_capture_requires_safety_declarations(tmp_path):
    m=make(tmp_path)
    doc=json.loads(m.read_text())
    doc['source_kind']='operator_declared_rf'
    m.write_text(json.dumps(doc))
    with pytest.raises(ValueError,match='dummy_load_confirmed'):analyze(m)
