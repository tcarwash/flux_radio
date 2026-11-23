#!/usr/bin/env python3
"""TX16B: predeclared physical CTCSS gain dynamic transfer on constant RF PA.

READ ONLY. Eight 185-ms source windows with REG_07 fixed at 100Hz,
REG_51 gain [OFF,8,16,32,50,64,32,OFF]. The highest full-on
source deviation should be significantly above the low-on level;
same 32-gain twice is a within-capture time/AGC negative control.
The RF PA itself is NEVER changed in the eight windows.
These are frequency-discriminator FM-deviation amplitudes, not RF AM.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from k6_tx16a_subaudio_rf_analyze import (
    FIRST_S,LAST_S,STEP_S,WINDOW_TRIM_S,
    detect_pa_rise,
)
from k6_tx_tone_rf_analyze import demod_raw,FS_PROC

GAIN=(0,8,16,32,50,64,32,0)
CTCSS_FREQ_HZ=100.
GRID=np.arange(89.0,111.01,.5)
LIMITS=dict(
    minimum_pa_duration_s=1.35,
    active_frequency_error_hz=4.,
    minimum_top_to_bottom_gain_ratio=2.50,
    minimum_top_to_off_tone_ratio=20.,
    duplicate_gain32_max_rel_difference=.15,
    minimum_positive_gain_steps=3,
    allowed_nonmonotonic_slack_fraction=.10,
)

def detect_source(f,start,stop,*,origin=FIRST_S,fs=FS_PROC):
    l=round((start-origin)*fs);r=round((stop-origin)*fs)
    if l<0 or r>len(f) or r-l<int(.1*fs):
        raise ValueError("CTCSS gain region outside captured RF")
    t=np.arange(l,r)/fs
    v=np.asarray(f[l:r],float)
    v=v-np.mean(v)
    amps=np.asarray([2*abs(np.mean(v*np.exp(-2j*np.pi*hz*t)))
                     for hz in GRID])
    idx=int(np.argmax(amps))
    known_idx=int(np.argmin(abs(GRID-CTCSS_FREQ_HZ)))
    return dict(
        measured_tone_hz=float(GRID[idx]),
        best_frequency_fm_deviation_hz=float(amps[idx]),
        expected_100hz_fm_deviation_hz=float(amps[known_idx]),
    )


def measure_windows(f,pa_start,*,origin=FIRST_S):
    result=[]
    for i,gain in enumerate(GAIN):
        start=pa_start+i*STEP_S+WINDOW_TRIM_S
        stop=pa_start+(i+1)*STEP_S-WINDOW_TRIM_S
        measured=detect_source(f,start,stop,origin=origin)
        result.append(dict(
            slot=i,programmed_ctcss_gain=gain,
            reg51_word=0x9000|gain if gain else 0,
            ctcss_frequency_word_0x07=2064,
            source_enabled=bool(gain),
            start_s=float(start),end_s=float(stop),
            **measured,
        ))
    return result


def qualify(regions,pa):
    if len(regions)!=8 or tuple(row["programmed_ctcss_gain"] for row in regions)!=GAIN:
        raise ValueError("wrong fixed gain ladder")
    src=np.array([row["expected_100hz_fm_deviation_hz"] for row in regions])
    enabled=[i for i in range(8) if GAIN[i]]
    freq_good=all(abs(regions[i]["measured_tone_hz"]-CTCSS_FREQ_HZ) <=
                  LIMITS["active_frequency_error_hz"] for i in enabled)
    top=float(src[5])
    off=float(np.median([src[0],src[7]]))
    gain8=float(src[1])
    repeat32_ratio=float(abs(src[3]-src[6])/max((src[3]+src[6])/2,1e-7))
    positive_steps=int(sum(
        bool(src[b] > src[a]*(1+.10))
        for a,b in ((1,2),(2,3),(3,4),(4,5))
    ))
    mostly_monotone=all(
        src[b] >= src[a]*(1-LIMITS["allowed_nonmonotonic_slack_fraction"])
        for a,b in ((1,2),(2,3),(3,4),(4,5))
    )
    accepted=(pa["pa_duration_s"]>=LIMITS["minimum_pa_duration_s"] and
              freq_good and
              top/max(gain8,1e-7)>=LIMITS["minimum_top_to_bottom_gain_ratio"] and
              top/max(off,1e-7)>=LIMITS["minimum_top_to_off_tone_ratio"] and
              repeat32_ratio<=LIMITS["duplicate_gain32_max_rel_difference"] and
              positive_steps>=LIMITS["minimum_positive_gain_steps"] and
              mostly_monotone)
    failed_no_response=(top<off*1.5 and
                        np.max(src[enabled])<off*1.5)
    return dict(
        verdict="dynamic_ctcss_fm_gain_confirmed" if accepted else
                ("no_detectable_ctcss_gain_modulation" if failed_no_response else "inconclusive"),
        gain_ladder=list(GAIN),
        measured_100hz_deviations_hz=[float(x) for x in src],
        gain64_over_gain8_deviation_ratio=float(top/max(gain8,1e-7)),
        gain64_over_disabled_deviation_ratio=float(top/max(off,1e-7)),
        gain32_duplicate_relative_difference=repeat32_ratio,
        distinct_steps_with_ten_percent_minimum=positive_steps,
        mostly_monotone=mostly_monotone,
        enabled_tone_frequency_correct=freq_good,
        expected_mean_rf_carrier_amplitude_or_power_controlled=False,
        fm_deviation_transfer_not_absolute_rf_envelope=True,
        thresholds=LIMITS,
    )


def analyze_file(path:Path):
    f,amp=demod_raw(path,early_s=FIRST_S,late_s=LAST_S)
    pa=detect_pa_rise(amp)
    regions=measure_windows(f,pa["pa_rise_s"])
    score=qualify(regions,pa)
    with path.open("rb") as fd:
        digest=hashlib.file_digest(fd,"sha256").hexdigest()
    return dict(
        study="TX16B B-chip CTCSS modulation gain transfer from actual SDR RF IQ",
        rf_iq_sha256=digest,source_iq=str(path),offline_only=True,
        constant_reg07_ctcss_frequency_hz=100,
        rf_pa_constant_across_ladder=True,
        independent_rf_amplitude_DAC_demonstrated=False,
        carrier=pa,windows=regions,qualification=score,
        caveat="Gain controls FM deviation at 100 Hz, NOT received or transmitted RF power."
    )

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--iq",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    args=p.parse_args(argv)
    if args.out.exists():p.error("refusing overwrite")
    data=analyze_file(args.iq)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(data,indent=2)+"\n")
    q=data["qualification"]
    print("result",q["verdict"],"gain64/gain8",round(q["gain64_over_gain8_deviation_ratio"],3),
          "repeat32 rel diff",round(q["gain32_duplicate_relative_difference"],4))
    print("gain-deviation pairs",list(zip(GAIN,np.round(q["measured_100hz_deviations_hz"],1))))
    print("saved",args.out)

if __name__=="__main__":
    main()
