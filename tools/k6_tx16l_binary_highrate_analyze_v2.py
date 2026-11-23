#!/usr/bin/env python3
"""TX16L v2 corrected-short-PA offline RF IQ decoder for 3 high-speed binary-FM payload rates.

One continuous RF PA, REG08 all-zero vs all-ones DCS source words.
First 180ms DCS023 pilot + four 85ms 1/0/1/0 controls alone train
source existence and 0/1 FM level threshold. Then THREE new 40bit
messages (SPEED/K6MOD/PIXEL) at fixed 4/3/2ms effective dwell.
No per-message timing, polarity, threshold or bit data is used for
calibration. All source and scoring rules frozen BEFORE physical IQ.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.signal import butter,sosfiltfilt
from scipy.ndimage import uniform_filter1d

from k6_tx_tone_rf_analyze import demod_raw,FS_PROC
from k6_tx16a_subaudio_rf_analyze import FIRST_S,LAST_S
from k6_tx16f_raw_dcs_rf_analyze import BAUD,bits,score_one_segment

# V2 erratum, frozen BEFORE second physical TX: original shared TX16A
# detector enforced >.99s, but TX16L's precommitted programmed PA
# waveform is .980s and frozen source acceptance is >=.94s.
# Preserve all envelope acquisition code verbatim; ONLY the envelope
# plausibility floor for this short variant changes to .90s. None of
# the pilot, control or payload scoring, margins or thresholds changes.
def detect_pa_rise_short(magnitude,*,fs=FS_PROC,origin=FIRST_S):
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
    if not .90<length<2.1:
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


MESSAGES=(b"SPEED",b"K6MOD",b"PIXEL")
BIT_S=(.004,.003,.002)
INTRO_S=.040
PILOT_S=.180
CTRL_S=.085
TAIL_S=.060
CTRL_BITS=(1,0,1,0)
DCS_PILOT=0x763813
LIMITS={
    "min_pa_duration_s":.94,
    "pilot_min_correlation":.45,
    "min_control_level_delta_hz":130.,
    "max_ctrl_repeat_difference_fraction":.30,
    "max_message_bit_errors_for_qualification":0,
}
# Fixed sampling windows in each symbol, relative to its nominal start.
BIT_MARGINS=((.0008,.0006),(.00055,.00045),(.00035,.00025))
assert len(MESSAGES)==len(BIT_S)==len(BIT_MARGINS)==3

def source_bits(byte_string):
    return tuple((b>>i)&1 for b in byte_string for i in range(7,-1,-1))

def layout(onset):
    pilot=(onset+INTRO_S,onset+INTRO_S+PILOT_S)
    t=pilot[1]
    controls=[]
    for bit in CTRL_BITS:
        controls.append((t,t+CTRL_S,bit));t+=CTRL_S
    messages=[]
    for msg,dt in zip(MESSAGES,BIT_S):
        bits_for_msg=source_bits(msg)
        region=[]
        for bit in bits_for_msg:
            region.append((t,t+dt,bit));t+=dt
        messages.append(region)
    return pilot,controls,messages,(t,t+TAIL_S)

def score_f(f,onset,*,origin=FIRST_S,fs=FS_PROC):
    if fs!=FS_PROC:raise ValueError("fixed 64kHz FM discriminator required")
    f=np.asarray(f,float)
    t=origin+np.arange(len(f))/fs
    y=sosfiltfilt(butter(4,260.,btype="lowpass",fs=fs,output="sos"),f)
    pilot,controls,groups,off=layout(onset)
    # Independent LSB/sign pilot proves source clock, not payload.
    band=sosfiltfilt(butter(4,[18.,360.],btype="bandpass",
                             fs=fs,output="sos"),f)[::32]
    bt=origin+np.arange(len(band))*32/fs
    m=(bt>=pilot[0]+.015)&(bt<pilot[1]-.015)
    trained=None
    for order in ("lsb","msb"):
        for sign in (-1,1):
            sc=score_one_segment(band[m],bt[m],bits(DCS_PILOT,order),
                                 False,sign)
            if trained is None or sc["correlation"]>trained["correlation"]:
                trained=dict(order=order,sign=sign,**sc)
    def mean_window(a,b,ma,mb):
        mask=(t>=a+ma)&(t<b-mb)
        if mask.sum()<80:raise ValueError("source word too short")
        return float(np.mean(y[mask]))
    measured=[]
    for a,b,bit in controls:
        measured.append(dict(known_bit=bit,start_s=a,
                             level_fm_hz=mean_window(a,b,.018,.016)))
    z=float(np.mean([x["level_fm_hz"] for x in measured if x["known_bit"]==0]))
    o=float(np.mean([x["level_fm_hz"] for x in measured if x["known_bit"]==1]))
    delta=float(o-z)
    sep=abs(delta)
    rep=max(abs(measured[0]["level_fm_hz"]-measured[2]["level_fm_hz"]),
            abs(measured[1]["level_fm_hz"]-measured[3]["level_fm_hz"]))
    repeat_ratio=rep/max(sep,1e-9)
    threshold=(z+o)/2
    results=[]
    for k,(wanted,dwell,group,(ma,mb)) in enumerate(
        zip(MESSAGES,BIT_S,groups,BIT_MARGINS)
    ):
        rows=[]
        for i,(a,b,expected) in enumerate(group):
            avg=mean_window(a,b,ma,mb)
            recovered=int(avg>threshold) if delta>0 else int(avg<threshold)
            rows.append(dict(bit_index=i,expected_bit=expected,
                             observed_bit=recovered,match=bool(recovered==expected),
                             mean_fm_hz=avg,threshold_offset_hz=avg-threshold))
        observed_bits=[r["observed_bit"] for r in rows]
        observed_bytes=bytes(sum(observed_bits[i+j]<<(7-j) for j in range(8))
                             for i in range(0,40,8))
        errors=sum(1 for r in rows if not r["match"])
        results.append(dict(
            region=k,intended_ascii=wanted.decode("ascii"),
            intended_hex=wanted.hex(),
            original_bits="".join(map(str,source_bits(wanted))),
            bit_interval_ms=dwell*1000,
            nominal_payload_bps=1/dwell,
            observed_hex=observed_bytes.hex(),
            observed_ascii="".join(chr(x) if 32<=x<=126 else "." for x in observed_bytes),
            observed_bits="".join(map(str,observed_bits)),
            decoded_exact=observed_bytes==wanted,
            bit_errors=int(errors),bits=40,
            error_rate=errors/40,
            samples_per_bit_windows_ms=[ma*1000,mb*1000],
            individual_bit_decisions=rows,
        ))
    return dict(
        pilot=trained,
        training_controls=measured,
        level0_hz=z,level1_hz=o,source_level_delta_hz=delta,
        source_level_separation_hz=sep,
        control_repeat_spread_fraction=float(repeat_ratio),
        receiver_threshold_hz=threshold,
        messages=results,
        pilot_and_controls_only_training=True,
        payload_source_clock_rate_never_fitted_from_payload=True,
        DCS_hardware_raw_23bit_source=True,
    )

def qualify(s,pa):
    limits=LIMITS
    pilot_ok=s["pilot"]["correlation"]>=limits["pilot_min_correlation"]
    levels_ok=(s["source_level_separation_hz"]>=limits["min_control_level_delta_hz"]
               and s["control_repeat_spread_fraction"]<=
               limits["max_ctrl_repeat_difference_fraction"])
    carrier_ok=pa["pa_duration_s"]>=limits["min_pa_duration_s"]
    good_source=bool(pilot_ok and levels_ok and carrier_ok)
    tiers=[]
    for r in s["messages"]:
        ok=bool(good_source and r["decoded_exact"] and
                r["bit_errors"]<=limits["max_message_bit_errors_for_qualification"])
        tiers.append(dict(message=r["intended_ascii"],
                          nominal_rate_bps=r["nominal_payload_bps"],
                          zero_error_qualified=ok,
                          bits_correct=40-r["bit_errors"],
                          bits_total=40,
                          exact_message=r["decoded_exact"]))
    highest=max((x["nominal_rate_bps"] for x in tiers
                 if x["zero_error_qualified"]),default=0)
    return dict(
        verdict=("highest_qualified_user_payload_rate_"+str(round(highest,2))+"_bps"
                 if highest else "no_zero_error_qualified_multirate_message"),
        highest_zero_error_message_rate_bps=float(highest),
        three_rates_independent_verdicts=tiers,
        pilot_verified=bool(pilot_ok),
        controls_verified=bool(levels_ok),
        RF_carrier_verified=bool(carrier_ok),
        precommitted_thresholds=limits,
        no_unframed_200bps_modem_claim=True,
        no_direct_RF_IQ_DAC_claim=True,
    )

def analyze_file(path):
    f,mag=demod_raw(path,early_s=FIRST_S,late_s=LAST_S)
    pa=detect_pa_rise_short(mag)
    score=score_f(f,pa["pa_rise_s"])
    q=qualify(score,pa)
    with path.open("rb") as fd:digest=hashlib.file_digest(fd,"sha256").hexdigest()
    return dict(study="TX16L v2 short-PA envelope compatibility fix; unchanged 250/333/500bps scorer",
                read_only=True,source_iq_path=str(path),
                source_iq_sha256=digest,
                FM_binary_levels_not_complex_RF_IQ=True,
                RF=pa,decode=score,qualification=q,
                pa_duration_detector_minimum_s=.90,
                acceptance_threshold_unchanged_from_v1=True,
                source_and_payload_scorer_identical_to_v1=True)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--iq",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    args=p.parse_args(argv)
    if args.out.exists():p.error("output already exists, refuse overwrite")
    x=analyze_file(args.iq)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(x,indent=2)+"\n")
    print("TX16L",x["qualification"]["verdict"])
    print("control levels",x["decode"]["level0_hz"],
          x["decode"]["level1_hz"],
          "pilot",x["decode"]["pilot"])
    for d in x["decode"]["messages"]:
        print(f"{d['intended_ascii']} {d['nominal_payload_bps']:.2f}bps",
              "decoded",d["observed_ascii"],d["observed_hex"],
              "errors",d["bit_errors"],"/40")
    print("saved",args.out)

if __name__=="__main__":
    main()
