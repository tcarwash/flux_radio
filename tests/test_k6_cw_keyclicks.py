"""Offline CW spectrum processor — no hardware or SDR access."""
from pathlib import Path
import hashlib
import json
import sys

import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from k6_cw_keyclicks import analyze, _bands, _spectrum, _ideal, _ratio


def test_cosine_ramp_has_lower_offcarrier_energy_than_abrupt_keying():
    rate=128000
    n=rate
    times=[(.20,.26),(.44,.50)]
    square=_ratio(_bands(_spectrum(_ideal(rate,n,times,0)),rate))
    five=_ratio(_bands(_spectrum(_ideal(rate,n,times,5)),rate))
    assert five['near']<square['near']-4,(five,square)
    assert five['mid']<square['mid']-8,(five,square)
    for ramp in (0,2,5,10):
        a=_ideal(rate,n,times,ramp)
        assert a.max()<=1 and a.min()>=0
        assert a[int(.21*rate)]>.99
        assert a[int(.27*rate)]==0


def test_keyclicks_physical_format_detects_two_dots_and_bad_hash(tmp_path):
    fs=1024000
    rate=fs
    n=int(7.0*fs)
    command=1005.
    start=1000.
    carrier_offset=-281344.
    rng=np.random.default_rng(418)
    data=rng.integers(123,132,2*n,dtype=np.uint8)
    rawfile=tmp_path/'cw.npy'
    meta=tmp_path/'cw-meta.json'
    runfile=tmp_path/'cw-run.json'
    for delta in (.71,.95):
        start_ix=int((command+delta-start)*fs)
        size=int(.054*fs)
        t=np.arange(size,dtype=np.float64)/fs
        tone=33*np.exp(2j*np.pi*carrier_offset*t)
        data[2*start_ix:2*(start_ix+size):2]=np.rint(127.5+tone.real).astype('u1')
        data[2*start_ix+1:2*(start_ix+size):2]=np.rint(127.5+tone.imag).astype('u1')
    np.save(rawfile,data)
    meta.write_text(json.dumps(dict(
        sample_rate_hz=fs,capture_center_hz=446250000,
        manual_gain_tenth_db=0,
        iq_raw_u8_sha256=hashlib.sha256(data).hexdigest()
    )))
    runfile.write_text(json.dumps(dict(
        tx_success=True,result=dict(result=8,returned=True),
        rx_start_epoch=start,module_start_epoch=command
    )))
    output=analyze(rawfile,meta,runfile)
    assert 445968000<output['observed_carrier_hz']<445969000
    assert len(output['detected_dot_intervals_rel_to_command'])==2
    a,b=output['detected_dot_intervals_rel_to_command']
    assert abs(a[0]-.71)<.005 and abs(b[0]-.95)<.005,(a,b)
    assert output['offband_resolved_above_idle_3db']['near']
    assert not output['tx_certification']
    assert output['raw_iq_sha256']==hashlib.sha256(data).hexdigest()
    corrupt=json.loads(meta.read_text());corrupt['iq_raw_u8_sha256']='0'*64
    meta.write_text(json.dumps(corrupt))
    with pytest.raises(ValueError,match='SHA256'):
        analyze(rawfile,meta,runfile)
