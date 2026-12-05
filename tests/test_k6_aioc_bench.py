"""Software-only gates for AIOC generated audio and RTL-SDR analysis.

No radio, AIOC USB, SDR, PTT, or playback device accessed.
"""
import importlib.util
from pathlib import Path
import sys
import wave

import numpy as np
import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from k6_aioc_fm_iq import evaluate, SAMPLE_RATE
from k6_aioc_tone_tx import write_tone


def test_tone_is_mono_s16_and_bounded(tmp_path):
    output = tmp_path / "tone.wav"
    metric = write_tone(output, 48000, 1000, .5, -30)
    assert metric["pcm_samples"] == 24000
    assert 800 <= metric["max_abs"] <= 1200
    with wave.open(str(output)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()) == (1,2,48000,24000)
        data = np.frombuffer(w.readframes(w.getnframes()),dtype="<i2")
        assert abs(int(data[0])) <= 1
        assert abs(int(data[-1])) <= 1
        assert np.max(abs(data)) < 32760


def test_iq_reader_identifies_fm_tone_and_dekeys(tmp_path):
    rate = SAMPLE_RATE
    n = rate * 4
    t = np.arange(n, dtype=np.float64) / rate
    active = (t >= .55) & (t <= 2.2)
    tone = (t >= .7) & (t <= 1.7)
    # Exactly known carrier and 800 Hz peak deviation around the 1-kHz tone.
    phase = 2 * np.pi * (93750 * t - (800 / (2 * np.pi * 1000)) * np.cos(2 * np.pi * 1000 * t))
    waveform = np.where(active, .55 * np.exp(1j * phase), 0).astype("<c8")
    rng = np.random.default_rng(20261205)
    waveform += .002 * (rng.standard_normal(n) + 1j*rng.standard_normal(n))
    path = tmp_path / "synthetic.c64"
    waveform.tofile(path)
    result = evaluate(path)
    assert result["analysis_only"]
    assert result["rf_carrier_visible"]
    assert result["modulation_tone_visible"]
    assert abs(result["carrier_offset_from_sdr_center_hz"] - 93750) < 40
    assert result["rf_on_off_power_db"] > 30
    assert result["demodulated_tone_noise_psd_db"] > 20
    assert 700 <= result["coherent_tone_deviation_peak_hz"] <= 900


def test_iq_reader_rejects_bad_sample_size(tmp_path):
    path=tmp_path/"broken.c64"
    path.write_bytes(b"1234567")
    with pytest.raises(ValueError, match="complete"):
        evaluate(path)
