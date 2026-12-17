"""Prevent half-cycle alias in inferred interleaved RF amplitude/phase analysis."""
import sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from ssb_exciter_ref_analysis import unwrap_delta_with_expected_frequency

def test_phase_wrap_selects_positive_3p44_rad_delta():
    true_delta=3.44
    wrapped=np.angle(np.exp(1j*true_delta))
    got=unwrap_delta_with_expected_frequency(wrapped,3.44/(2*np.pi))
    assert abs(got-true_delta)<1e-9

def test_phase_wrap_selects_negative_delta():
    true_delta=-4.1
    wrapped=np.angle(np.exp(1j*true_delta))
    got=unwrap_delta_with_expected_frequency(wrapped,true_delta/(2*np.pi))
    assert abs(got-true_delta)<1e-9
