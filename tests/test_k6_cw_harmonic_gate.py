import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from k6_cw_harmonic_gate import analyze


def test_detects_two_matching_cw_dots_but_not_noise(tmp_path):
    fs=1024000
    start=1000.
    command=1004.
    center=892200000
    real_fundamental=445976000
    freq=2*real_fundamental-center
    rng=np.random.default_rng(713)
    count=fs*7
    raw=rng.integers(124,132,2*count,dtype=np.uint8)
    outfile=tmp_path/'cw.raw'
    metadata=tmp_path/'cw.json'
    report=tmp_path/'module.json'
    def write():
        raw.tofile(outfile)
        metadata.write_text(json.dumps(dict(
            fs=fs,center_hz=center,sample_bytes=len(raw),
            sha256=hashlib.sha256(raw).hexdigest(),
            start_epoch=start,end_epoch=start+7,gain_tenth_db=200)))
        report.write_text(json.dumps(dict(
            module_start_epoch=command,tx_attempted=True,
            tx_success=False,error='Module completion not received')))
    write()
    quiet=analyze(outfile,metadata,report,fundamental_hz=real_fundamental)
    assert not quiet['two_dot_harmonic_candidate']
    for t in (.49,.73):
        sample=int((command+t-start)*fs)
        n=int(.055*fs)
        x=np.arange(n)/fs
        z=np.exp(2j*np.pi*freq*x)
        raw[2*sample:2*(sample+n):2]=np.rint(127.5+20*z.real).astype(np.uint8)
        raw[2*sample+1:2*(sample+n):2]=np.rint(127.5+20*z.imag).astype(np.uint8)
    write()
    signal=analyze(outfile,metadata,report,fundamental_hz=real_fundamental)
    assert signal['two_dot_harmonic_candidate'],signal
    assert len(signal['observed_intervals'])==2
    assert signal['completion_ack_received'] is False
    metadata_data=json.loads(metadata.read_text())
    metadata_data['sha256']='x'*64
    metadata.write_text(json.dumps(metadata_data))
    with pytest.raises(ValueError,match='SHA256'):
        analyze(outfile,metadata,report,fundamental_hz=real_fundamental)
