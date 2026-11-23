#!/usr/bin/env python3
"""TX-16C: read-only SDR RF FM discriminator two-source coexistence test.

Predeclared source mask for 8 x 185-ms windows: OFF, HIGH, BOTH,
LOW, BOTH, HIGH, OFF, OFF (last is guard). HIGH is REG_70/71 1100Hz
audio tone; LOW is REG_51/07 100Hz CTCSS. Both may operate within
the SAME keyed FM carrier; no rekey, mic, FSK FIFO or LO frequency edits.

The stored waveform and fixed thresholds are committed before RF.
No audio FM phase is mistaken for direct arbitrary RF-IQ control.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from k6_tx16a_subaudio_rf_analyze import (
    detect_pa_rise,FIRST_S,LAST_S,STEP_S,WINDOW_TRIM_S,
)
from k6_tx_tone_rf_analyze import demod_raw,FS_PROC

SOURCE_MASK=(0,1,3,2,3,1,0,0)
HIGH_HZ=1100.0
LOW_HZ=100.0
HIGH_SEARCH=np.arange(1070.,1131.,.5)
LOW_SEARCH=np.arange(80.,121.,.5)
LIMITS=dict(
    min_detected_pa_duration_s=1.35,
    max_allowed_freq_error_hz=8.0,
    minimum_single_source_to_off_ratio=5.0,
    min_joint_to_solo_amplitude_ratio=.45,
    max_joint_to_solo_amplitude_ratio=1.60,
    max_wrong_component_fraction_in_solo_or_off=.25,
)

def matched_frequency(f,t0_idx,frequency_grid,fs=FS_PROC):
    x=np.asarray(f,dtype=float)
    if len(x)<1500:raise ValueError("insufficient RF discriminator samples")
    x=x-np.mean(x)
    t=np.arange(t0_idx,t0_idx+len(x))/fs
    amps=np.asarray([
        2*abs(np.mean(x*np.exp(-2j*np.pi*fr*t)))
        for fr in frequency_grid
    ])
    i=int(np.argmax(amps))
    return dict(estimated_hz=float(frequency_grid[i]),
                fm_deviation_hz=float(amps[i]))


def score_sources(f,origin,rf_start,*,fs=FS_PROC):
    regions=[]
    for i,mask in enumerate(SOURCE_MASK):
        left=rf_start+i*STEP_S+WINDOW_TRIM_S
        right=rf_start+(i+1)*STEP_S-WINDOW_TRIM_S
        lo=round((left-origin)*fs)
        hi=round((right-origin)*fs)
        if lo<0 or hi>len(f) or hi-lo<.10*fs:
            raise ValueError(f"RF source window {i} outside recording")
        sub=f[lo:hi]
        high=matched_frequency(sub,lo,HIGH_SEARCH,fs=fs)
        low=matched_frequency(sub,lo,LOW_SEARCH,fs=fs)
        regions.append(dict(index=i,source_mask=int(mask),
            high_enabled=bool(mask&1),low_enabled=bool(mask&2),
            high_tone_hz=high["estimated_hz"],
            high_fm_deviation_hz=high["fm_deviation_hz"],
            low_tone_hz=low["estimated_hz"],
            low_fm_deviation_hz=low["fm_deviation_hz"],
            window_start_s=float(left),window_end_s=float(right)))
    return regions


def qualify(regions,pa):
    if len(regions)!=8 or tuple(x["source_mask"] for x in regions)!=SOURCE_MASK:
        raise ValueError("scorer expects exactly the fixed TX16C waveform")
    high_single=float(np.median([regions[i]["high_fm_deviation_hz"]
                                 for i in (1,5)]))
    low_single=float(regions[3]["low_fm_deviation_hz"])
    high_off=float(np.median([regions[i]["high_fm_deviation_hz"]
                              for i in (0,3,6,7)]))
    low_off=float(np.median([regions[i]["low_fm_deviation_hz"]
                             for i in (0,1,5,6,7)]))
    highs_joint=[regions[i]["high_fm_deviation_hz"]/max(high_single,1e-9)
                 for i in (2,4)]
    lows_joint=[regions[i]["low_fm_deviation_hz"]/max(low_single,1e-9)
                for i in (2,4)]
    frequency_accuracy=all(
        abs(regions[i]["high_tone_hz"]-HIGH_HZ)<LIMITS["max_allowed_freq_error_hz"]
        for i in (1,2,4,5)
    ) and all(
        abs(regions[i]["low_tone_hz"]-LOW_HZ)<LIMITS["max_allowed_freq_error_hz"]
        for i in (2,3,4)
    )
    ratio_high=float(high_single/max(high_off,1e-9))
    ratio_low=float(low_single/max(low_off,1e-9))
    coexist=all(LIMITS["min_joint_to_solo_amplitude_ratio"]<=x<=
                LIMITS["max_joint_to_solo_amplitude_ratio"]
                for x in highs_joint+lows_joint)
    # The high-only state must NOT create a 100-Hz component;
    # low-only must not create 1100 Hz. Same for both-off windows.
    gated=all(
        regions[i]["low_fm_deviation_hz"] <
        LIMITS["max_wrong_component_fraction_in_solo_or_off"]*low_single
        for i in (0,1,5,6,7)
    ) and all(
        regions[i]["high_fm_deviation_hz"] <
        LIMITS["max_wrong_component_fraction_in_solo_or_off"]*high_single
        for i in (0,3,6,7)
    )
    good=all((
        pa["pa_duration_s"] >= LIMITS["min_detected_pa_duration_s"],
        frequency_accuracy,
        ratio_high >= LIMITS["minimum_single_source_to_off_ratio"],
        ratio_low >= LIMITS["minimum_single_source_to_off_ratio"],
        coexist,gated,
    ))
    return dict(
        verdict="simultaneous_independent_fm_confirmed" if good else "inconclusive",
        high_solo_fm_deviation_hz=high_single,
        low_solo_fm_deviation_hz=low_single,
        high_off_reference_deviation_hz=high_off,
        low_off_reference_deviation_hz=low_off,
        high_solo_to_off_ratio=ratio_high,
        low_solo_to_off_ratio=ratio_low,
        high_deviation_joint_to_solo_ratios=[float(x) for x in highs_joint],
        low_deviation_joint_to_solo_ratios=[float(x) for x in lows_joint],
        all_enabled_tone_frequency_estimates_match=frequency_accuracy,
        independent_gating_confirmed=gated,
        joint_amplitudes_plausible_linear_superposition=coexist,
        amplitude_combination_is_RF_FM_deviation_not_PA_envelope=True,
        rf_complex_iq_evm_or_spectral_purity_measured=False,
        thresholds=LIMITS,
    )


def analyze_file(path:Path):
    f,amp=demod_raw(path,early_s=FIRST_S,late_s=LAST_S)
    pa=detect_pa_rise(amp)
    scores=score_sources(f,FIRST_S,pa["pa_rise_s"])
    result=qualify(scores,pa)
    with path.open("rb") as fd:
        digest=hashlib.file_digest(fd,"sha256").hexdigest()
    return dict(
        study="Flux TX16C simultaneous RFIC audio tone + subaudio FM generator",
        offline_only=True,source_complex_rf_iq=str(path),
        source_rf_iq_sha256=digest,
        returned_data_are_FM_discriminator_measurements=True,
        arbitrary_RF_IQ_DAC_demonstrated=False,
        source_mask=SOURCE_MASK,high_hz=HIGH_HZ,low_hz=LOW_HZ,
        carrier=pa,regions=scores,qualification=result,
        caveat="Superposition of two FM deviation sources is not direct I/Q, RF amplitude or calibrated output spectrum."
    )


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--iq",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    args=p.parse_args(argv)
    if args.out.exists():p.error("refuse overwrite")
    result=analyze_file(args.iq)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(result,indent=2)+"\n")
    q=result["qualification"]
    print("verdict",q["verdict"])
    print("high solo",round(q["high_solo_fm_deviation_hz"],1),
          "low solo",round(q["low_solo_fm_deviation_hz"],1))
    print("joint high ratios",np.round(q["high_deviation_joint_to_solo_ratios"],3),
          "joint low ratios",np.round(q["low_deviation_joint_to_solo_ratios"],3))
    for i,row in enumerate(result["regions"]):
        print("window",i,"mask",row["source_mask"],
              "high Hz",row["high_tone_hz"],
              "deviation",round(row["high_fm_deviation_hz"],1),
              "low Hz",row["low_tone_hz"],
              "deviation",round(row["low_fm_deviation_hz"],1))
    print("saved",args.out)

if __name__=="__main__":
    main()
