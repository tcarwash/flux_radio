import json,sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from ssb_twotone_analysis import compare, spectrum
from ssb_k6_twotone_seq import generate
CAL=json.loads((ROOT/'tools/upstream_ssb/data/k6b_fskhold_coarse.json').read_text())

def test_measured_cal_sequence_and_envelope():
    seq,meta=generate(CAL)
    assert len(seq)==200 and set(seq)<={25,26,33,34}
    assert meta['phase_rms_rad']<.05
    d=compare(CAL)
    assert 6.3<d['envelope_peak_to_trough_db']<6.4
    assert d['phase_only']['tones']['300']['dbc']>-20
    assert d['ideal_envelope_with_quantized_phase']['tones']['300']['dbc']<-30
    assert abs(d['ideal_linear_ssb']['tones']['1300']['dbc']-20*np.log10(.35))<.1

def test_spectral_ratio():
    rate=32000;t=np.arange(3200)/rate
    d=spectrum(np.exp(2j*np.pi*800*t)+.35*np.exp(2j*np.pi*1300*t)+.01*np.exp(-2j*np.pi*800*t),rate)
    assert abs(d['usb_lsb_db']-10*np.log10((1+.35**2)/.01**2))<.2
