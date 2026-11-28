"""Synthetic receive-only signal-processing checks; never require an SDR or radio."""
import importlib.util
from pathlib import Path

import numpy as np
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'tools/k6_70cm_survey.py'
spec = importlib.util.spec_from_file_location('k6_70cm_survey', SCRIPT)
survey = importlib.util.module_from_spec(spec)
spec.loader.exec_module(survey)


def test_frequency_axis_and_candidate_spectral_bump():
    count = survey.FFT_N * 10
    t = np.arange(count) / survey.RATE
    # Simulate a station centered on candidate 446.075 MHz.
    offset = survey.CANDIDATES_HZ[0] - survey.CENTER_HZ
    rng = np.random.default_rng(4)
    iq = 4.0 * np.exp(2j * np.pi * offset * t) + (rng.normal(size=count) + 1j*rng.normal(size=count))
    iq = np.clip(np.rint(127.5 + np.array([iq.real, iq.imag]).T.reshape(-1)), 0, 255).astype(np.uint8)
    hz, power = survey.spectrum(iq.tobytes())
    readings = survey.metrics(hz, power)
    assert len(hz) == survey.FFT_N
    assert readings['446.075'] > 10
    assert readings['446.075'] > readings['446.150'] + 8


def test_invalid_iq_rejected():
    with pytest.raises(ValueError, match='complete I/Q'):
        survey.spectrum(bytes(201))
    with pytest.raises(ValueError, match='Insufficient'):
        survey.spectrum(bytes(1000))


def test_national_calling_frequency_not_in_candidate_set():
    assert survey.CALLING_HZ == 446_000_000
    assert survey.CALLING_HZ not in survey.CANDIDATES_HZ
