"""Offline FFT detector checks; never accesses RF hardware."""
from __future__ import annotations
import hashlib
import sys
import json
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from k6_harmonic_rxtx_compare import analyze


def test_detects_short_harmonic_and_rejects_background(tmp_path: Path):
    fs = 1024000
    secs = 9
    rng = np.random.default_rng(27)
    raw = rng.integers(123, 133, size=fs*secs*2, dtype=np.uint8)
    iq = tmp_path/'iq.raw'
    expected = 892000000
    observed_fundamental = 445975687
    center = 892200000
    tone_hz = 2*observed_fundamental-center
    start = 1000.0
    tx = 1004.5
    metadata = tmp_path/'meta.json'
    report = tmp_path/'tx.json'
    def write():
        raw.tofile(iq)
        metadata.write_text(json.dumps({
            'center_hz': center,
            'expected_harmonic_hz': expected,
            'nominal_tx_hz': 446000000,
            'fs': fs,
            'gain_tenth_db': 200,
            'measured_tuner_gain_tenth_db': 207,
            'start_epoch': start,
            'end_epoch': start+secs,
            'sample_bytes': len(raw),
            'sha256': hashlib.sha256(raw).hexdigest(),
        }))
        report.write_text(json.dumps({'tx_success':True,
            'ptt_start_epoch':tx,'ptt_end_epoch':tx+.8}))
    write()
    quiet = analyze(iq, metadata, report, harmonic=2,
                    observed_fundamental_hz=observed_fundamental)
    assert not quiet['rf_correlated_candidate'], quiet

    first = int((tx+.02-start)*fs)
    count = int(.34*fs)
    t = np.arange(count,dtype=np.float64)/fs
    signal = np.exp(2j*np.pi*tone_hz*t)
    raw[2*first:2*(first+count):2] = np.clip(np.rint(127.5+25*signal.real),0,255).astype('u1')
    raw[2*first+1:2*(first+count):2] = np.clip(np.rint(127.5+25*signal.imag),0,255).astype('u1')
    write()
    result = analyze(iq, metadata, report, harmonic=2,
                     observed_fundamental_hz=observed_fundamental)
    assert result['rf_correlated_candidate'], result
    assert abs(result['candidate_hz']-2*observed_fundamental)<100
    assert result['candidate_on_off_db']>15
    assert result['claim_of_transmitter_harmonic'] is False
    metadata_data=json.loads(metadata.read_text())
    metadata_data['sha256']='0'*64
    metadata.write_text(json.dumps(metadata_data))
    with pytest.raises(ValueError,match='hash'):
        analyze(iq, metadata, report, harmonic=2,
                observed_fundamental_hz=observed_fundamental)
