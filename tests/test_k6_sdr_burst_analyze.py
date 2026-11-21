"""Offline synthetic I/Q tests of the SDR burst detector (zero radio access)."""
from pathlib import Path
import sys

import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from k6_sdr_burst_analyze import measure


def make_iq(fs=256000,duration=2.0,burst=False):
    n=round(fs*duration)
    rng=np.random.default_rng(33)
    z=(rng.normal(0,1,n)+1j*rng.normal(0,1,n)).astype(np.complex64)
    if burst:
        s=int(.6*fs)
        e=int(.9*fs)
        k=np.arange(e-s,dtype=np.float64)
        z[s:e] += 18*np.exp(2j*np.pi*17500*k/fs)
    a=np.empty(2*n,dtype=np.uint8)
    a[::2]=np.clip(np.round(127.5+z.real),0,255).astype(np.uint8)
    a[1::2]=np.clip(np.round(127.5+z.imag),0,255).astype(np.uint8)
    return a


def test_burst_detector_finds_bounded_carrier():
    r=measure(make_iq(burst=True),256000)
    assert r["detected_segments"]
    x=r["detected_segments"][0]
    assert abs(x["start_s"]-.6)<.05
    assert abs(x["duration_s"]-.3)<.08
    assert r["carrier_peak_offset_hz"]==pytest.approx(17500,abs=40)
    assert r["strongest_fft_bin_elevation_db"]>20
    assert r["adc_clip_fraction"]==0


def test_noise_only_has_no_bursts():
    r=measure(make_iq(),256000)
    assert r["detected_segments"]==[]
    assert r["strongest_fft_bin_elevation_db"]<10


def test_invalid_iq_rejected():
    for raw in (np.zeros(10,dtype=np.uint8),np.zeros(1024,dtype=np.int16)):
        with pytest.raises(ValueError):
            measure(raw,256000)
