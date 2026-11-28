"""Synthetic phase-true SDR guardrail for the known-training PDM analyzer."""
import json
from pathlib import Path
import sys

import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from k6_tx_pdm_vector import build
from k6_tx_pdm_analyze import analyze,FS


def ideal_synthetic_iq(*,seed=7)->np.ndarray:
    _,m=build(seed=607)
    t=np.arange(round(1.45*FS),dtype=np.float64)/FS
    burst_start=.7959
    preamble_delay=.0242
    origin=burst_start+preamble_delay
    bits=("01"*128)+("0"*32)+("1"*32)+m["pdm_chip_bits"]
    chip=np.fromiter((int(c) for c in bits),dtype=np.int8)
    ix=np.floor((t-origin)*4800).astype(int)
    base=m["deviation_hz_hypothesis_from_gain21_iq"]*(2*chip[np.clip(ix,0,1023)]-1)
    base=np.where((ix>=0)&(ix<1024),base,0.)
    phase=np.cumsum(-280500+base)*(2*np.pi/FS)
    keyed=(t>=burst_start)&(t<origin+1024/4800)
    x=4*keyed*np.exp(1j*phase)
    rng=np.random.default_rng(seed)
    x+=.35*(rng.standard_normal(len(t))+1j*rng.standard_normal(len(t)))
    raw=np.empty(2*len(t),dtype=np.uint8)
    raw[::2]=np.clip(np.rint(x.real+127.5),0,255).astype("uint8")
    raw[1::2]=np.clip(np.rint(x.imag+127.5),0,255).astype("uint8")
    return raw


def test_phase_true_synthetic_passes_heldout_native_complex_iq():
    _,manifest=build()
    rep=analyze(ideal_synthetic_iq(),manifest)
    assert rep["training_symbol_errors"]==0
    assert rep["heldout_symbol_errors"]<=3
    assert rep["phase_alignment_training_native_coherence"]>.97
    assert rep["complex_phase_models"]["ideal_native_2fsk"]["heldout_complex_coherence"]>.93
    assert rep["complex_phase_models"]["target_8fsk"]["heldout_complex_coherence"]>.70
    assert .795<rep["burst_start_s"]<.797
    assert abs(rep["phase_training_alignment_time_s"]-(.7959+.0242+320/4800))<.000055


def test_nonbinary_chip_truth_is_rejected():
    _,manifest=build()
    bad=dict(manifest,pdm_chip_bits="*"*len(manifest["pdm_chip_bits"]))
    with pytest.raises(ValueError,match="bad PDM"):
        analyze(ideal_synthetic_iq(),bad)


def test_no_real_hardware_io_allowed():
    src=(ROOT/"tools/k6_tx_pdm_analyze.py").read_text()
    for forbidden in ("import serial","open_port(","LiveLink(","tx_on(","run_module(",
                      "RtlCapture(","rtlsdr_open","ptt_hold("):
        assert forbidden not in src
