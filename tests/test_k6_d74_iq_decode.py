"""Offline RTL-SDR tuning and AX.25 FCS integration tests; no hardware."""
from __future__ import annotations

from pathlib import Path
import sys

import numpy as np
import pytest
from scipy import signal

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from k6_d74_iq_decode import (
    decode_iq, iq_from_u8, estimate_offset, identify_rf_bursts,
)

from modem import aprs


def test_iq_shape_and_dtype_validation():
    for invalid in (np.arange(5,dtype=np.uint8),
                    np.arange(6,dtype=np.int16),
                    np.arange(6,dtype=np.uint8).reshape(2,3)):
        with pytest.raises(ValueError):
            iq_from_u8(invalid)
    converted=iq_from_u8(np.array([128,126,127,129],dtype=np.uint8))
    assert converted.shape==(2,)
    assert converted[0]==pytest.approx(.5-1.5j)


def test_rejects_noise_as_rf_burst():
    rng=np.random.default_rng(38)
    noise=(rng.normal(size=128000)+1j*rng.normal(size=128000)).astype(np.complex64)
    with pytest.raises(ValueError,match="No trustworthy"):
        estimate_offset(noise,256000,-70000)


def synthetic_fm_iq(frame):
    """Build one 1200-baud AX.25 frame with 10 kHz SDR offset and 8-bit IQ."""
    fs=256000
    af,_=aprs.packet_audio([frame],fs=32000,pre_flags=24)
    low=np.concatenate([np.zeros(8000),af,np.zeros(6400)])
    high=signal.resample_poly(low,8,1)
    n=len(high)
    phase=np.cumsum((-80000+2000*high)*(2*np.pi/fs))
    carrier=45*np.exp(1j*phase)
    carrier[:64000]=0  # one quarter second of RF silence
    carrier[-51200:]=0
    rng=np.random.default_rng(7)
    carrier+=rng.normal(0,.3,n)+1j*rng.normal(0,.3,n)
    raw=np.empty(2*n,dtype=np.uint8)
    raw[::2]=np.rint(np.clip(127.5+carrier.real,0,255)).astype("uint8")
    raw[1::2]=np.rint(np.clip(127.5+carrier.imag,0,255)).astype("uint8")
    return raw,fs


def test_synthetic_offset_afsk_yields_crc_valid_ax25():
    frame=aprs.frame("AG7SU-7","APRS",">Flux IQ decoder synthetic test")
    raw,fs=synthetic_fm_iq(frame)
    audio,result=decode_iq(raw,fs,144460000,144390000)
    assert len(audio)>24000
    assert result["sdr_offset_hz_assumed"] == -10000
    assert result["correction_hz"] == pytest.approx(0, abs=400)
    assert result["frequency_channel_mismatch"] is False
    assert result["estimated_rf_hz"] == pytest.approx(144390000,abs=400)
    assert result["uncorrected_apparent_rf_hz"] == pytest.approx(144380000,abs=400)
    assert result["max_hdlc_flags"]>=10
    assert result["crc_valid_ax25_frames"]>=1
    assert any(f["hex"]==frame.hex() for f in result["frames"])
    assert any("AG7SU-7>APRS:" in f["ax25"] for f in result["frames"])

def test_uncorrected_mode_preserves_raw_offset_diagnostic():
    frame=aprs.frame("AG7SU-7","APRS",">IQ calibration control")
    raw,fs=synthetic_fm_iq(frame)
    _audio,result=decode_iq(raw,fs,144460000,144390000,sdr_offset_hz=0)
    assert result["sdr_offset_hz_assumed"] == 0
    assert result["correction_hz"] == pytest.approx(-10000,abs=400)
    assert result["frequency_channel_mismatch"] is True
    assert result["estimated_rf_hz"] == pytest.approx(144380000,abs=400)
    assert any(f["hex"]==frame.hex() for f in result["frames"])

def test_burst_segmentation_rejects_noise_and_separates_transmissions():
    frame=aprs.frame("AG7SU-7","APRS",">Two synthetic RF events")
    raw,fs=synthetic_fm_iq(frame)
    quiet=np.tile(np.array([127,128],dtype=np.uint8),fs)
    together=np.concatenate([raw,quiet,raw])
    z=iq_from_u8(together)
    bursts=identify_rf_bursts(z,fs,-80000)
    assert len(bursts)==2
    assert bursts[0]["end_s"] < bursts[1]["start_s"]
    assert all(b["peak_channel_db"]>6 for b in bursts)
    # Strong but short energy spikes (or pure random noise) do not count.
    noise=np.random.default_rng(42).normal(size=2*fs)
    bursts=identify_rf_bursts(noise.astype(np.complex64),fs,-80000)
    assert bursts==[]


def test_decoder_reports_burst_quality_without_inventing_callsigns():
    frame=aprs.frame("AG7SU-7","APRS",">Burst quality synthetic test")
    raw,fs=synthetic_fm_iq(frame)
    _audio,result=decode_iq(raw,fs,144460000,144390000)
    assert result["rf_burst_count"]==1
    assert result["rf_bursts"][0]["peak_channel_db"]>5
    assert result["rf_bursts"][0]["max_hdlc_flags"]>5
    assert result["rf_bursts"][0]["crc_valid_ax25_frames"]>=1
    assert result["crc_valid_ax25_frames"]>=1

def test_two_distinct_synthetic_ax25_bursts_decode_independently():
    first=aprs.frame("AG7SU-7","APRS",">first separated RF event")
    second=aprs.frame("AG7SU-7","APRS",">second separated RF event")
    raw_a,fs=synthetic_fm_iq(first)
    raw_b,_=synthetic_fm_iq(second)
    raw=np.concatenate([raw_a,np.tile([127,128],fs).astype(np.uint8),
                        raw_b])
    _audio,result=decode_iq(raw,fs,144460000,144390000)
    assert result["rf_burst_count"]==2
    assert all(b["crc_valid_ax25_frames"]>=1 for b in result["rf_bursts"])
    found={entry["hex"] for entry in result["frames"]}
    assert {first.hex(),second.hex()}<=found
