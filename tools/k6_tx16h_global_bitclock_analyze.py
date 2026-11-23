#!/usr/bin/env python3
"""TX16H prospective SDR RF test: global REG08 bit-clock continuity.

A 220ms *pilot only* learns LSB/MSB, FM discriminator sign, and the
23-bit clock phase. Unlike TX16G, NO codeword phase is fit in ANY
heldout interval. New RAW C/D words and changed word order qualify
whether a single globally advancing DCS clock explains mid-frame
updates, including 48ms word dwell (~6.45bit).

This scores decoded instantaneous FM frequency, not RF carrier IQ.
The 30ms windows are exploratory only. All thresholds freeze before RF.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfiltfilt

from k6_tx_tone_rf_analyze import demod_raw,FS_PROC
from k6_tx16a_subaudio_rf_analyze import FIRST_S,LAST_S,detect_pa_rise
from k6_tx16f_raw_dcs_rf_analyze import BAUD,bits,score_one_segment,normalized_correlation

WORDS=(0x763813,0x2eaa77,0x0f4a48,0x5b1b33,0x3dacd2) # pilot/A/B/C/D
EXPECT=(0,3,4,1,2,3,4,1,3,2,4,2,1,3,2,4,1,3)
DURATIONS=(.220,.185,.185,.095,.095,.095,
           .048,.048,.048,.048,.048,.048,.048,.048,
           .030,.030,.030,.030)
INTRO_S=.040
TAIL_S=.060
DOWNSAMPLE=32
FS2=FS_PROC//DOWNSAMPLE
LIMITS={
    "min_pa_s":1.45,
    "min_rf_on_off_ratio":3.0,
    "pilot_min_correlation":.53,
    "long_min_correlation":.45,
    "long_min_margin":.16,
    "long_required":2,
    "medium_min_correlation":.42,
    "medium_min_margin":.10,
    "medium_required":2,
    "short_48ms_min_correlation":.48,
    "short_48ms_min_margin":.08,
    "short_48ms_required":6,  # /8, a prospective heldout test
}
assert len(EXPECT)==len(DURATIONS)==18

def layout(pa_on):
    first=(pa_on,pa_on+INTRO_S)
    states=[]
    t=first[1]
    for d in DURATIONS:
        states.append((t,t+d))
        t+=d
    return first,states,(t,t+TAIL_S)

def trim_for(d):
    return (.019 if d>=.15 else (.012 if d>=.090 else (.008 if d>=.045 else .006)))

def source_at(t,updates,model,pilot_code_phase):
    """Return bit index and word index for three frozen source behaviors."""
    u=np.asarray(updates)
    state=np.clip(np.searchsorted(u,t,side="right")-1,0,len(EXPECT)-1)
    if model=="global_bit_clock":
        return state,np.floor((t*BAUD+pilot_code_phase)%23).astype(int)
    if model=="reset_on_write":
        # Permit one common reset phase, determined from PILOT only.
        start_phase=(u[0]*BAUD+pilot_code_phase)%23
        return state,np.floor(((t-u[state])*BAUD+start_phase)%23).astype(int)
    if model=="frame_boundary_latch":
        # At each DCS frame wrap, chip selects the most recent
        # programmed word; source writes before next boundary wait.
        serial_counter=np.floor(t*BAUD+pilot_code_phase)
        frame_start_clock=serial_counter-(serial_counter%23)
        frame_start_t=(frame_start_clock-pilot_code_phase)/BAUD
        state=np.clip(np.searchsorted(u,frame_start_t,side="right")-1,0,len(EXPECT)-1)
        return state,(serial_counter%23).astype(int)
    raise ValueError(model)

def compare_source_models(y,t,updates,order,sign,pilot_phase,holdout_windows):
    # This is a *frozen pilot-only* comparison; no search, no
    # cross-correlation shift, no heldout clock, no phase fit.
    mask=np.zeros(len(t),dtype=bool)
    for i in range(1,len(holdout_windows)):
        a,b=holdout_windows[i]
        tr=trim_for(DURATIONS[i])
        mask|=(t>=a+tr)&(t<b-tr)
    observed=y[mask]
    tc=t[mask]
    out={}
    for model in ("global_bit_clock","reset_on_write","frame_boundary_latch"):
        src,ix=source_at(tc,updates,model,pilot_phase)
        predict=np.array([bits(w,order) for w in WORDS])
        pred=sign*predict[np.asarray(EXPECT)[src],ix]
        out[model]=normalized_correlation(observed,pred)
    return out

def score_f(f,pa_on,*,origin=FIRST_S,fs=FS_PROC):
    if fs!=FS_PROC:raise ValueError("64k/s FM discriminator required")
    sos=butter(4,[18.,360.],btype="bandpass",fs=fs,output="sos")
    y=sosfiltfilt(sos,np.asarray(f,float))[::DOWNSAMPLE]
    t=origin+np.arange(len(y))/FS2
    off0,windows,off1=layout(pa_on)
    def take(a,b,trim):
        mask=(t>=a+trim)&(t<b-trim)
        if int(mask.sum())<20:raise ValueError("truncated source window")
        return y[mask],t[mask]
    off_rms=float(np.median([np.std(take(*w,.006)[0]) for w in (off0,off1)]))
    actual=[]
    for i,(a,b) in enumerate(windows):
        xx,tt=take(a,b,trim_for(DURATIONS[i]))
        actual.append((xx,tt,float(np.std(xx))))
    active_rms=float(np.median([x[2] for x in actual]))
    # Pilot-only clock state training.
    pilot=actual[0]
    winner=None
    for order in ("lsb","msb"):
        for sign in (-1,1):
            s=score_one_segment(pilot[0],pilot[1],bits(WORDS[0],order),
                                False,sign)
            if winner is None or s["correlation"]>winner["correlation"]:
                winner=dict(order=order,sign=sign,**s)
    scored=[]
    for i,(xx,tt,rms) in enumerate(actual):
        fixed_index=np.floor((tt*BAUD+winner["code_phase_bits"])%23).astype(int)
        options=[]
        for word in WORDS:
            prediction=winner["sign"]*bits(word,winner["order"])[fixed_index]
            options.append(dict(word=hex(word),
                                correlation=normalized_correlation(xx,prediction)))
        options.sort(key=lambda v:v["correlation"],reverse=True)
        expected=next(v for v in options if v["word"]==hex(WORDS[EXPECT[i]]))
        wrong=max(v["correlation"] for v in options if v is not expected)
        scored.append(dict(
            region_index=i,
            category=("pilot" if i==0 else ("long" if i<=2 else
                      ("medium_95ms" if i<=5 else
                       ("short_48ms" if i<=13 else "micro_30ms_exploratory")))),
            dwell_ms=int(DURATIONS[i]*1000+0.5),
            expected_word=hex(WORDS[EXPECT[i]]),
            winning_word=options[0]["word"],
            correct=(options[0] is expected),
            expected_fixed_clock_corr=expected["correlation"],
            expected_minus_best_wrong_margin=expected["correlation"]-wrong,
            rms_hz=rms,
            alternatives=options
        ))
    updates=np.array([a for a,b in windows])
    hypotheses=compare_source_models(y,t,updates,winner["order"],
                                     winner["sign"],winner["code_phase_bits"],windows)
    return dict(pilot_fitted_bit_clock=winner,
                trained_using_region_indexes=[0],
                global_phase_heldout_adjustments=0,
                on_off_ac_rms_ratio=active_rms/max(off_rms,1e-9),
                off_ac_rms_hz=off_rms,
                source_hypotheses=hypotheses,
                regions=scored,
                sample_rate_after_decimation=FS2,
                bit_rate_bps=BAUD,
                new_non_golay_words=[hex(WORDS[3]),hex(WORDS[4])],
                caveat="30ms excerpts ~4bits and not in success criterion")

def qualification(scored,pa):
    r=scored["regions"]
    def ok(v,minimum,margin):
        return (v["correct"] and v["expected_fixed_clock_corr"]>=minimum
                and v["expected_minus_best_wrong_margin"]>=margin)
    full=sum(ok(x,LIMITS["long_min_correlation"],
                LIMITS["long_min_margin"]) for x in r[1:3])
    medium=sum(ok(x,LIMITS["medium_min_correlation"],
                  LIMITS["medium_min_margin"]) for x in r[3:6])
    short=sum(ok(x,LIMITS["short_48ms_min_correlation"],
                 LIMITS["short_48ms_min_margin"]) for x in r[6:14])
    short_raw=sum(x["correct"] for x in r[6:14])
    micro=sum(x["correct"] for x in r[14:])
    pilot_ok=r[0]["expected_fixed_clock_corr"]>=LIMITS["pilot_min_correlation"]
    carrier_ok=(pa["pa_duration_s"]>=LIMITS["min_pa_s"]
                and scored["on_off_ac_rms_ratio"]>=LIMITS["min_rf_on_off_ratio"])
    qualified=bool(pilot_ok and carrier_ok
                  and full==LIMITS["long_required"]
                  and medium>=LIMITS["medium_required"]
                  and short>=LIMITS["short_48ms_required"])
    return dict(verdict=("global_bit_clock_persists_through_48ms_word_updates"
                         if qualified else
                         ("DCS_FM_present_but_48ms_global_clock_unverified"
                          if carrier_ok else "no_qualified_DCS_FM")),
                pilot_qualified=pilot_ok,
                carrier_and_source_qualified=carrier_ok,
                full_regions_correct=full,full_total=2,
                medium_95ms_correct=medium,medium_total=3,
                short_48ms_qualified=short,short_total=8,
                short_48ms_plain_correct=int(short_raw),
                micro_30ms_plain_correct_exploratory=int(micro),
                micro_30ms_total_exploratory=4,
                micro_30ms_not_in_acceptance=True,
                frozen_thresholds=LIMITS,
                no_continuous_payload_bitstream_claim=True,
                no_direct_RF_IQ_DAC_claim=True)

def analyze_file(path):
    f,mag=demod_raw(path,early_s=FIRST_S,late_s=LAST_S)
    pa=detect_pa_rise(mag)
    s=score_f(f,pa["pa_rise_s"])
    q=qualification(s,pa)
    with path.open("rb") as fd:digest=hashlib.file_digest(fd,"sha256").hexdigest()
    return dict(study="TX16H prospective globally aligned raw DCS23 48ms word changes",
                raw_iq_path=str(path),raw_iq_sha256=digest,
                read_only=True,RF_audio_FM_discriminator_not_IQ_DAC=True,
                carrier=pa,score=s,qualification=q)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--iq",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    args=p.parse_args(argv)
    if args.out.exists():p.error("refusing to overwrite")
    report=analyze_file(args.iq)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(report,indent=2)+"\n")
    print("TX16H",report["qualification"]["verdict"])
    print("pilot",report["score"]["pilot_fitted_bit_clock"])
    print("models",report["score"]["source_hypotheses"])
    print("qual", {k:v for k,v in report["qualification"].items()
                  if k.endswith("_correct") or k.endswith("_qualified")})
    for x in report["score"]["regions"]:
        print(f"{x['region_index']:02d}",x["category"],x["expected_word"],
              x["winning_word"],round(x["expected_fixed_clock_corr"],3),
              round(x["expected_minus_best_wrong_margin"],3))
    print("saved",args.out)

if __name__=="__main__":
    main()
