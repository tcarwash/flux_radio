import copy
import json
import sys
from pathlib import Path

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from k6_tx35_readiness import evaluate

def proposed():
    return json.loads((ROOT/'config/k6-tx35-pa-step-proposed.json').read_text())


def test_typed_manifest_is_never_a_hardware_launch_authorization():
    raw=proposed()
    result=evaluate(raw)
    assert not result['paper_prerequisites_complete']
    assert result['radio_keyup_authorized_by_this_tool'] is False
    assert 'verified_total_attenuation_db' in result['unresolved']
    assert 'independently_approved_issue_38_exclusive_lease' in result['unresolved']
    p=raw['physical_prerequisites']
    for k in p:
        if isinstance(p[k],bool):p[k]=True
    p.update(verified_total_attenuation_db=40.0,
        measured_low_power_rf_output_watts=0.2,
        receiver_max_input_dbm=-5.0)
    result=evaluate(raw)
    assert result['paper_prerequisites_complete']
    assert result['radio_keyup_authorized_by_this_tool'] is False
    raw['physical_tx_authorized']=True
    assert 'static_manifest_cannot_grant_physical_tx_authorization' in evaluate(raw)['unresolved']


def test_attenuation_and_fixed_timing_guards_fail_closed():
    raw=proposed()
    raw['lab_guard']['stage_down_ms']=300
    with pytest.raises(ValueError,match='safety invariant'):evaluate(raw)
    raw=proposed()
    raw['auto_start_allowed']=True
    with pytest.raises(ValueError,match='autostart'):evaluate(raw)
    raw=proposed()
    p=raw['physical_prerequisites']
    p.update(verified_total_attenuation_db=2.0,
             measured_low_power_rf_output_watts=1.0,
             receiver_max_input_dbm=0.)
    assert 'estimated_receiver_input_lacks_6dB_headroom' in evaluate(raw)['unresolved']
