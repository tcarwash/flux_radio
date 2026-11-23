"""TX-16A read-only RF CTCSS discriminator, synthetic validation and false positive controls."""
from pathlib import Path
import sys

import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from k6_tx16a_subaudio_rf_analyze import (
    FIRST_S,FS_PROC,STEP_S,EXPECTED_HZ,PREDECLARED_LIMITS,
    detect_pa_rise,score_windows,qualify,
)


def synthetic_rf(*,tones=True,noise=12,seed=615):
    fs=FS_PROC
    t=FIRST_S+np.arange(round(1.9*fs))/fs
    onset=.810
    end=onset+8*STEP_S
    rng=np.random.default_rng(seed)
    amp=rng.uniform(.04,.12,len(t))
    active=(t>=onset)&(t<end)
    amp[active]=5.0+rng.normal(0,.1,int(active.sum()))
    # Independent RF FM-discriminator output. A steady carrier CFO/drift
    # is not a subaudio tone; it must not trigger tone classification.
    f=345+1.5*(t-1.5)+rng.normal(0,noise,len(t))
    if tones:
        for i,frequency in enumerate(EXPECTED_HZ):
            begin=onset+i*STEP_S
            end=begin+STEP_S
            if frequency>0:
                mask=(t>=begin)&(t<end)
                f[mask]+=410*np.sin(2*np.pi*frequency*(t[mask]-begin)+.4)
    return f,amp,t,onset


def test_detect_pa_rise_from_complex_rf_envelope():
    f,amp,t,onset=synthetic_rf()
    m=detect_pa_rise(amp)
    assert abs(m["pa_rise_s"]-onset)<.014
    assert abs(m["pa_duration_s"]-8*STEP_S)<.025
    assert m["ratio_carrier_to_noise"]>10


def test_synthetic_dynamic_ctcss_retune_is_positive():
    f,amp,t,onset=synthetic_rf()
    pa=detect_pa_rise(amp)
    plateaus=score_windows(f,FIRST_S,pa["pa_rise_s"])
    for i in (1,2,3,4,6):
        assert abs(plateaus[i]["frequency_estimate_hz"]-EXPECTED_HZ[i])<3
        assert plateaus[i]["expected_modulation_deviation_hz"]>300
    result=qualify(plateaus,pa)
    assert result["verdict"]=="immediate_retune_confirmed"
    assert result["correctly_classified_enabled_regions"]==5
    assert result["direct_reg07_unchanged_reg51_regions_2_3_4_correct"]
    assert result["on_to_off_low_frequency_deviation_ratio"]>10


def test_unmodulated_carrier_cannot_be_misclassified_as_subaudio_success():
    f,amp,t,onset=synthetic_rf(tones=False)
    pa=detect_pa_rise(amp)
    plateaus=score_windows(f,FIRST_S,pa["pa_rise_s"])
    result=qualify(plateaus,pa)
    assert result["verdict"]!="immediate_retune_confirmed"
    assert result["correctly_classified_enabled_regions"]<4


def test_out_of_window_guard_for_missing_rf():
    f,amp,t,onset=synthetic_rf()
    with pytest.raises(ValueError):
        score_windows(f[:int(.5*FS_PROC)],FIRST_S,onset)


def test_reject_noise_only_no_conducted_carrier():
    f,amp,t,onset=synthetic_rf()
    rng=np.random.default_rng(3)
    with pytest.raises(ValueError,match="carrier"):
        detect_pa_rise(rng.uniform(.01,.1,len(amp)))


def test_posthoc_radio_source_cannot_be_accessed_by_analyzer():
    source=(ROOT/"tools/k6_tx16a_subaudio_rf_analyze.py").read_text()
    for marker in ("RtlCapture(", "run_module(", "open_port(",
                   "import serial", "tx_on(", "mutate_library("):
        assert marker not in source
    assert "offline_only=True" in source
    assert PREDECLARED_LIMITS["min_correct_enabled_windows"]==4


@pytest.mark.parametrize("run",("01","02"))
def test_real_rf_capture_when_available(run):
    p=Path.home()/(
        "flux-bench/tx-injection-20261122/tone-oscillator/"
        f"tx16a-subaudio-run{run}.npy"
    )
    if not p.exists():pytest.skip("TX16A physical trial has not been performed")
    from k6_tx16a_subaudio_rf_analyze import analyze_file
    r=analyze_file(p)
    assert r["qualification"]["verdict"]=="immediate_retune_confirmed",r
    assert r["carrier"]["pa_duration_s"]<1.8
    assert r["qualification"]["correctly_classified_enabled_regions"]==5
    assert r["qualification"]["direct_reg07_unchanged_reg51_regions_2_3_4_correct"]
    assert r["qualification"]["on_to_off_low_frequency_deviation_ratio"]>100
