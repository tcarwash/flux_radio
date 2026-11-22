"""RX-only RTL2832U APRS detector: synthetic narrow-band input."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from k6_d74_rtl_watch import (
    FS, CHUNK, CENTER_HZ, TARGET_HZ, DEFAULT_SDR_OFFSET_HZ,
    channel_energy_db, nearest_tuner_gain,
)


def iq_bytes(z):
    stacked=np.column_stack((z.real+127.5,z.imag+127.5))
    return np.rint(np.clip(stacked,0,255)).astype(np.uint8).ravel()


def test_noise_does_not_trigger():
    rng=np.random.default_rng(102)
    samples=rng.normal(size=CHUNK)+1j*rng.normal(size=CHUNK)
    assert channel_energy_db(iq_bytes(samples))<6


def test_aprs_channel_tone_triggers():
    rng=np.random.default_rng(2)
    noise=rng.normal(size=CHUNK)+1j*rng.normal(size=CHUNK)
    t=np.arange(CHUNK)/FS
    offset=TARGET_HZ-CENTER_HZ+DEFAULT_SDR_OFFSET_HZ
    tone=noise+45*np.exp(2j*np.pi*offset*t)
    assert channel_energy_db(iq_bytes(tone))>13
    assert channel_energy_db(iq_bytes(noise))<6


def test_off_channel_tone_ignored():
    t=np.arange(CHUNK)/FS
    other=25*np.exp(-2j*np.pi*100000*t)
    assert channel_energy_db(iq_bytes(other))<6


def test_select_safe_supported_sdr_gain():
    available=[0,87,125,197,280,364]
    assert nearest_tuner_gain(available,10)==87
    assert nearest_tuner_gain(available,20)==197
    with pytest.raises(ValueError):
        nearest_tuner_gain(available,50)
    with pytest.raises(ValueError):
        nearest_tuner_gain([],10)

def test_sdr_offset_compensation_is_channel_specific():
    rng=np.random.default_rng(412)
    t=np.arange(CHUNK)/FS
    nominal=TARGET_HZ-CENTER_HZ
    iq=iq_bytes(rng.normal(size=CHUNK)+1j*rng.normal(size=CHUNK) +
                20*np.exp(2j*np.pi*(nominal-10000)*t))
    corrected=channel_energy_db(iq,target_offset=nominal-10000)
    uncorrected=channel_energy_db(iq,target_offset=nominal)
    assert corrected>12
    # A 10 kHz-wide detector can still see off-edge signal energy,
    # but correct centering must improve it substantially.
    assert corrected>uncorrected+3
