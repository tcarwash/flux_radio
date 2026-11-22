"""Independent synthetic and negative controls for adaptive Bell 202 timing."""
from __future__ import annotations

import numpy as np
import pytest

from modem import aprs, bell202_clock


def sample_packet(start_baud=1200, end_baud=None, snr_db=None):
    """Known *test-only* data, never supplied to the decoder itself."""
    frame = aprs.frame("N0CALL-4", "APRS", ">Clock recovery experiment")
    line = aprs.hdlc_bits([frame], pre_flags=24)
    fs = 8000
    baud = np.linspace(start_baud,
                       start_baud if end_baud is None else end_baud,
                       len(line))
    boundaries = np.rint(np.r_[0, np.cumsum(fs/baud)]).astype(int)
    at = np.minimum(np.searchsorted(boundaries,
                    np.arange(boundaries[-1]), side="right")-1, len(line)-1)
    freqs = np.where(line[at] == 1, 1200, 2200)
    audio = 55*np.sin(np.cumsum(2*np.pi*freqs/fs))
    if snr_db is not None:
        noise = np.random.default_rng(38).normal(size=len(audio))
        noise *= np.sqrt(np.mean(audio*audio)/np.mean(noise*noise) /
                         (10**(snr_db/10)))
        audio += noise
    recording = np.pad(np.rint(np.clip(170+audio, 0, 253)).astype(np.uint8),
                       (200, 1000), constant_values=170)
    return recording, frame, fs


@pytest.mark.parametrize("baud", [1191, 1196, 1200, 1203, 1208])
def test_clock_acquisition_handles_fixed_baud(baud):
    x, expected, fs = sample_packet(baud)
    result = bell202_clock.decode(x, fs)
    assert result["max_acquisition_flags"] >= 4
    assert 1 <= result["candidates_tested"] <= 8
    hits = [f for f in result["frames"] if f["frame"] == expected]
    assert len(hits) == 1
    assert 0 <= hits[0]["start_s"] < hits[0]["end_s"] <= len(x)/fs
    assert hits[0]["clock_adjustments"] > 0


@pytest.mark.parametrize("start,end", [(1194, 1206), (1190, 1210)])
def test_phase_and_rate_follow_drift_through_frame(start, end):
    x, expected, fs = sample_packet(start, end)
    result = bell202_clock.decode(x, fs)
    assert any(hit["frame"] == expected for hit in result["frames"])


def test_moderate_audio_noise_survives_and_crc_is_required():
    x, expected, fs = sample_packet(1200, 1200, snr_db=15)
    result = bell202_clock.decode(x, fs)
    assert [hit["frame"] for hit in result["frames"]] == [expected]


def test_random_noise_has_neither_frame_nor_false_lock():
    rng = np.random.default_rng(410)
    x = rng.integers(70, 230, size=8192, dtype=np.uint8)
    result = bell202_clock.decode(x, 8904.35)
    assert result["frames"] == []
    assert result["max_acquisition_flags"] < 6


def test_opening_flags_are_not_packets():
    # 40 flag bytes sent using NRZI, but no AX.25 UI frame or valid FCS.
    raw = [0, 1, 1, 1, 1, 1, 1, 0]*40
    bits = []
    tone = 1
    for bit in raw:
        if bit == 0:
            tone ^= 1
        bits.append(tone)
    audio = aprs.afsk(np.asarray(bits, dtype=np.int8), fs=8000)
    x = np.pad(np.rint(170+55*audio), (200, 2500), constant_values=170)
    result = bell202_clock.decode(x, 8000)
    assert result["max_acquisition_flags"] >= 4
    assert result["frames"] == []


@pytest.mark.parametrize("x,fs", [
    (np.array([0.0, 1.0]), 8000),
    (np.zeros(8192), 4000),
    (np.full(8192, np.nan), 8000),
    (np.zeros((2, 8192)), 8000),
])
def test_rejects_invalid_input(x, fs):
    with pytest.raises(ValueError):
        bell202_clock.decode(x, fs)
