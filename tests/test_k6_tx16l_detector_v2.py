"""TX16L v2 single-purpose PA detector compatibility fix.

Precommitted original TX16L radio waveform is ~980ms PA-on,
but old TX16A envelope detector hard-rejected RF shorter than 990ms
before running the already-frozen >=940ms source acceptance gate.
This new independent read-only scorer changes ONLY envelope
plausibility to >900ms. Source & payload test remain unchanged.
"""
import inspect
import sys
from pathlib import Path
import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests'),str(ROOT/'tools')]

from k6_tx16a_subaudio_rf_analyze import FIRST_S,FS_PROC,detect_pa_rise as old_detector
from k6_tx16l_binary_highrate_analyze_v2 import (
    detect_pa_rise_short,
    score_f as v2_score,
    qualify as v2_qualify,
    MESSAGES as v2_messages,
    BIT_S as v2_bitperiod,
    LIMITS as v2_limits,
)
from k6_tx16l_binary_highrate_analyze import (
    score_f as v1_score,
    qualify as v1_qualify,
    MESSAGES as v1_messages,
    BIT_S as v1_bitperiod,
    LIMITS as v1_limits,
)


def envelope(duration,*,start=1.05,fs=FS_PROC):
    t=FIRST_S+np.arange(int(1.9*fs))/fs
    mag=np.full(len(t),.1)
    mag[(t>=start)&(t<start+duration)]=7.0
    return mag


def test_new_detector_accepts_980ms_precommitted_carrier():
    mag=envelope(.980)
    result=detect_pa_rise_short(mag)
    assert .94<=result["pa_duration_s"]<=1.04
    with pytest.raises(ValueError,match="RF interval implausible"):
        old_detector(mag)


@pytest.mark.parametrize("duration",(.65,.80))
def test_new_detector_still_refuses_missing_or_too_short_carrier(duration):
    with pytest.raises(ValueError):
        detect_pa_rise_short(envelope(duration))


def test_v2_payload_scoring_and_thresholds_are_identical():
    assert inspect.getsource(v2_score)==inspect.getsource(v1_score)
    assert inspect.getsource(v2_qualify)==inspect.getsource(v1_qualify)
    assert v2_limits==v1_limits and v2_limits["min_pa_duration_s"]==.94
    assert v2_messages==v1_messages==(b"SPEED",b"K6MOD",b"PIXEL")
    assert v2_bitperiod==v1_bitperiod==(.004,.003,.002)


def test_unchanged_source_only_analysis_is_read_only():
    source=inspect.getsource(detect_pa_rise_short)
    assert "uniform_filter1d" in source
    assert "if not .90<length<2.1" in source
    for forbidden in ("RtlCapture(", "run_module(", "open_port(", "fd_write("):
        assert forbidden not in source


@pytest.mark.parametrize("run",("01","02","03"))
def test_v2_physical_replay_if_saved(run):
    p=Path.home()/("flux-bench/tx-injection-20261122/tone-oscillator/"
                   f"tx16l-highrate-run{run}.npy")
    if not p.exists():pytest.skip("TX16L live RF recording not yet available")
    import hashlib,json
    from k6_tx16l_binary_highrate_analyze_v2 import analyze_file
    r=analyze_file(p)
    assert r["source_iq_sha256"]==hashlib.sha256(p.read_bytes()).hexdigest()
    assert r["RF"]["pa_duration_s"]>=v2_limits["min_pa_duration_s"]
    assert [m["intended_ascii"] for m in r["decode"]["messages"]]==[
        "SPEED","K6MOD","PIXEL"]
    assert len(r["qualification"]["three_rates_independent_verdicts"])==3
    # Regression of the original precommitted rate-tier outcomes.
    # This assertion was added AFTER the physical study and never
    # changes the earlier qualification thresholds.
    assert [m["bit_errors"] for m in r["decode"]["messages"]]==[0,9,16]
    assert r["qualification"]["highest_zero_error_message_rate_bps"]==250
    h=json.loads(p.with_suffix(".json").read_text())["hardware_lab_transaction"]
    assert h["module_completion"]["result"]==120
    assert h["original_module_restored"] and h["original_radio_frequency_restored"]
