"""Offline envelope cadence model limitations, no hardware claims."""
import json,sys
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from ssb_polar_oversample_model import simulate

PHASE=json.loads((ROOT/'tools/upstream_ssb/data/k6b_fskhold_coarse.json').read_text())
GAIN=json.loads((ROOT/'tools/upstream_ssb/data/k6b_paoff_amp_coarse.json').read_text())

def test_sampling_rate_alone_does_not_add_measured_gain_levels():
    low=simulate(PHASE,GAIN,2000,.65,(0x12,0x0a),0)
    high=simulate(PHASE,GAIN,4000,.65,(0x12,0x0a),0)
    assert low['gain_writes']==high['gain_writes']==100
    assert abs(low['usb_lsb_db']-high['usb_lsb_db'])<1e-7
    assert abs(low['unwanted_300_dbc']-high['unwanted_300_dbc'])<1e-7

def test_third_gain_code_changes_model_not_guaranteed_better():
    two=simulate(PHASE,GAIN,4000,.65,(0x12,0x0a),100)
    three=simulate(PHASE,GAIN,4000,.9,(0x1a,0x12,0x0a),100)
    assert three['gain_writes']>two['gain_writes']
    assert three['usb_lsb_db']<two['usb_lsb_db']

def test_reject_uncharacterized_gain_and_update_rate():
    with pytest.raises(ValueError):
        simulate(PHASE,GAIN,4000,.65,(0x16,0x0a),0)
    with pytest.raises(ValueError):
        simulate(PHASE,GAIN,3000,.65,(0x12,0x0a),0)
