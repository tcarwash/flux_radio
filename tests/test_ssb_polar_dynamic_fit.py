"""Offline first-order gain fit: no live radio or RF-test implications."""
import sys
from pathlib import Path
import numpy as np
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from ssb_polar_dynamic_fit import response,fit_envelope,GAIN_LOW_RATIO

def test_recover_synthetic_effective_gain_time_constants():
    envelope=response(.75,.74,.31,GAIN_LOW_RATIO,duration=.08)
    f=fit_envelope(envelope*0.012)
    assert abs(f['tau_reduction_ms']-.74)<.14,f
    assert abs(f['tau_increase_ms']-.31)<.14,f
    assert f['relative_rms_error']<.01

def test_fit_rejects_insufficient_duration():
    with pytest.raises(ValueError):
        fit_envelope(np.ones(500))

def test_response_and_gain_ratio_bounds():
    arr=response(.75,.74,.31,.40)
    assert len(arr)==2560
    assert .40<min(arr)<max(arr)<1.
