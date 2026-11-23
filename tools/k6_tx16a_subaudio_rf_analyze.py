#!/usr/bin/env python3
"""TX-16A conducted RF: measure *independent* low-frequency CTCSS modulator.

READ-ONLY offline analysis of saved 1.024-MS/s RTL-SDR raw complex RF IQ.
The 8-window / 185ms source program is frozen in tx16a_subaudio_probe.c.

Hypothesis: REG_07 primary CTCSS tone frequency changes during the SAME
keyed TX (no rekey, TX PLL, MICIN or REG_70/71 change).

Only RF PA rise is used to acquire the timeline. Frequency labels and
qualification thresholds are predeclared, not fitted on audio heldout.
The FM discriminator is receiver-conditioned; measured CTCSS frequency
and deviation are not calibrated RF carrier I/Q or output power.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import uniform_filter1d

from k6_tx_tone_rf_analyze import demod_raw,FS_PROC

FIRST_S=.65
LAST_S=2.55
STEP_S=.185
WINDOW_TRIM_S=.025
EXPECTED_HZ=(0.,100.,67.,151.4,100.,0.,203.5,0.)
SEARCH_GRID=np.arange(55.,221.,.75)
ENABLED=(1,2,3,4,6)
OFF=(0,5,7)
PREDECLARED_LIMITS={
    "min_transmission_duration_s":1.35,
    "max_transmission_duration_s":1.80,
    "maximum_enabled_tone_frequency_error_hz":8.0,
    "min_correct_enabled_windows":4,
    "min_enabled_median_modulation_to_off_ratio":4.0,
    "min_monotone_reference_ratio":2.5,
    "max_rfic_before_after_tuning_time_s":0.025,
}


def detect_pa_rise(magnitude,*,fs=FS_PROC,origin=FIRST_S):
    magnitude=np.asarray(magnitude,dtype=float)
    if len(magnitude)<int(.7*fs):
        raise ValueError("missing RF magnitude samples")
    smooth=uniform_filter1d(magnitude,size=int(.006*fs))
    # First .1 s is known pre-transmission receiver noise, isolated from
    # the fixture's 50 ms RSSI hold and module's 60ms preparation time.
    noise=float(np.quantile(smooth[:int(.065*fs)],.90))
    peak=float(np.quantile(smooth,.96))
    if peak<max(1.5,noise*4):
        raise ValueError("no resolved conducted RF carrier above SDR noise")
    threshold=max(1.5,noise*4,peak*.18)
    yes=(smooth>threshold).astype(np.int8)
    # Require >=30 ms consecutive carrier to reject small SDR glitches.
    integ=uniform_filter1d(yes.astype(float),size=max(1,int(.03*fs)))
    indices=np.flatnonzero(integ>.92)
    if len(indices)<int(.9*fs):
        raise ValueError("RF occupied interval too short")
    first=max(0,int(indices[0]-.015*fs))
    last=min(len(magnitude)-1,int(indices[-1]+.015*fs))
    length=(last-first)/fs
    if not .99<length<2.1:
        raise ValueError(f"RF interval implausible {length:.3f}s")
    return dict(
        pa_rise_s=float(origin+first/fs),
        pa_fall_s=float(origin+last/fs),
        pa_duration_s=float(length),
        noise_magnitude_p90=float(noise),
        carrier_magnitude_p96=float(peak),
        ratio_carrier_to_noise=float(peak/max(noise,1e-6)),
        magnitude_threshold=float(threshold),
    )


def tone_scores(f,*,fs=FS_PROC,start_idx=0):
    x=np.asarray(f,dtype=float)
    if x.ndim!=1 or len(x)<1500:
        raise ValueError("too few discriminator samples")
    x=x-np.median(x)
    t=np.arange(start_idx,start_idx+len(x),dtype=float)/fs
    # Projection includes noninteger tone cycles; a real sine at 67 Hz
    # is strong for a 135-ms window (~9 cycles). Endpoint leakage is
    # compensated by comparing with equal-length quiet controls.
    score=np.array([2*abs(np.mean(x*np.exp(-2j*np.pi*hz*t)))
                    for hz in SEARCH_GRID])
    best=int(np.argmax(score))
    return dict(best_hz=float(SEARCH_GRID[best]),
                best_modulation_hz=float(score[best]),
                all_frequency_hz=[float(x) for x in SEARCH_GRID],
                all_power_hz=[float(x) for x in score])


def score_windows(f,origin_s,pa_rise_s,*,fs=FS_PROC):
    regions=[]
    for i,expected in enumerate(EXPECTED_HZ):
        first=pa_rise_s+i*STEP_S+WINDOW_TRIM_S
        last=pa_rise_s+(i+1)*STEP_S-WINDOW_TRIM_S
        lo=round((first-origin_s)*fs)
        hi=round((last-origin_s)*fs)
        if lo<0 or hi>len(f) or hi-lo<int(.10*fs):
            raise ValueError(f"window {i} outside captured RF")
        measured=tone_scores(f[lo:hi],fs=fs,start_idx=lo)
        nearest=int(np.argmin(abs(SEARCH_GRID-expected))) if expected else None
        amplitude_at_expected=float(measured["all_power_hz"][nearest]) if nearest is not None else None
        regions.append(dict(
            slot=i,on=bool(expected),expected_tone_hz=expected,
            frequency_estimate_hz=measured["best_hz"],
            best_modulation_deviation_hz=measured["best_modulation_hz"],
            expected_modulation_deviation_hz=amplitude_at_expected,
            frequency_error_hz=abs(measured["best_hz"]-expected) if expected else None,
            region_start_s=float(first),region_end_s=float(last),
            source_reg07_word=(0,2064,1383,3126,2064,0,4202,0)[i],
            source_reg51_mode=0 if i in OFF else 0x9032,
        ))
    return regions


def qualify(regions,pa):
    if len(regions)!=8:raise ValueError("exactly eight TX16A windows required")
    correct=[r for r in regions if r["on"] and r["frequency_error_hz"] <=
             PREDECLARED_LIMITS["maximum_enabled_tone_frequency_error_hz"]]
    off_peak=np.median([r["best_modulation_deviation_hz"] for r in regions
                        if not r["on"]])
    on_signal=np.median([r["expected_modulation_deviation_hz"] for r in regions
                         if r["on"]])
    enabled_ratio=float(on_signal/max(float(off_peak),1e-7))
    direct_changes=all(regions[i]["frequency_error_hz"]<=8.
                       for i in (2,3,4))
    large_enough=pa["pa_duration_s"]>=PREDECLARED_LIMITS[
        "min_transmission_duration_s"]
    positive=bool(len(correct)>=4 and direct_changes and
                  enabled_ratio>=PREDECLARED_LIMITS[
                      "min_enabled_median_modulation_to_off_ratio"] and
                  large_enough)
    negative=bool(all(r["expected_modulation_deviation_hz"]<
                      float(off_peak)*1.5 for r in regions if r["on"]))
    return dict(
        verdict="immediate_retune_confirmed" if positive else
                ("no_rfic_subaudio_rf_response" if negative else "inconclusive"),
        correctly_classified_enabled_regions=len(correct),
        total_enabled_regions=len(ENABLED),
        on_to_off_low_frequency_deviation_ratio=enabled_ratio,
        direct_reg07_unchanged_reg51_regions_2_3_4_correct=direct_changes,
        no_subaudio_reference_median_peak_deviation_hz=float(off_peak),
        enabled_tone_median_expected_deviation_hz=float(on_signal),
        predeclared_thresholds=PREDECLARED_LIMITS,
        emission_power_or_spectrum_mask_measured=False,
        actual_carrier_complex_phase_independently_commandable=False,
    )


def analyze_file(path:Path):
    f,amp=demod_raw(path,early_s=FIRST_S,late_s=LAST_S)
    pa=detect_pa_rise(amp)
    windows=score_windows(f,FIRST_S,pa["pa_rise_s"])
    score=qualify(windows,pa)
    with path.open("rb") as fd:
        digest=hashlib.file_digest(fd,"sha256").hexdigest()
    return dict(
        study="Flux TX16A subaudio CTCSS generator dynamic retune under same TX key",
        source_rf_iq=str(path),
        rf_iq_sha256=digest,
        offline_only=True,
        programmed_tone_path="REG_51 enable/gain and REG_07 bank-0 primary CTCSS word",
        other_tone_oscillator_REG_70_71_not_mutated=True,
        external_sdr_unlocked_and_unattenuated_power_unknown=True,
        direct_rf_iq_waveform_control_demonstrated=False,
        carrier=pa,plateaus=windows,qualification=score,
        caution="Stationary FM tone frequency, not a general signed baseband DAC or measured RF carrier phase EVM."
    )


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--iq",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    args=p.parse_args(argv)
    if args.out.exists():p.error("refusing overwrite")
    r=analyze_file(args.iq)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(r,indent=2)+"\n")
    print("PA",round(r["carrier"]["pa_duration_s"],2),
          "s; verdict",r["qualification"]["verdict"])
    for row in r["plateaus"]:
        print("step",row["slot"],"expected",row["expected_tone_hz"],
              "measured",round(row["frequency_estimate_hz"],1),
              "deviation",round(row["best_modulation_deviation_hz"],1))
    print("saved",args.out)

if __name__=="__main__":
    main()
