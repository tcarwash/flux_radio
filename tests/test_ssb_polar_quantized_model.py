"""Offline evidence-backed amplitude quantizer checks; no RF performance claim."""
import sys,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from ssb_polar_quantized_model import polar_models
def test_coarse_amp_model_changes_two_tone_spurs():
    phase=json.loads((ROOT/'tools/upstream_ssb/data/k6b_fskhold_coarse.json').read_text())
    amp=json.loads((ROOT/'tools/upstream_ssb/data/k6b_paoff_amp_coarse.json').read_text())
    d=polar_models(phase,amp)
    assert 6.3<d['required_envelope_range_db']<6.4
    assert sum(d['nearest_counts'].values())==200
    assert set(d['nearest_counts'])=={'0x1A','0x12'}
    assert d['coarse_nearest_code']['tones']['300']['dbc'] < d['phase_only']['tones']['300']['dbc']-5
    assert d['coarse_nearest_code']['tones']['1300']['dbc'] > d['phase_only']['tones']['1300']['dbc']+2
