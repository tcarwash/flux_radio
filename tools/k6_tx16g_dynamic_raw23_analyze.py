#!/usr/bin/env python3
"""TX16G: rapid raw23 DCS register-update timing discrimination from RF IQ.

Program: 40ms off, standard DCS023 pilot 240ms, RAW A/B 220ms each,
alternating A/B 105ms x4, alternating A/B 48ms x4, 60ms off.
All updates made under ONE RF key; DCS bit clock fixed at 134.4bps.

The first 240ms PILOT only chooses serial bit-order and FM sign.
A separate cyclic phase per source word is nuisance framing (REG08 may
reset serializer); no source baud, orientation or sign is fitted to
heldout data. 48ms regions are EXPLORATORY: only ~6.5 emitted bits,
and matching them by a free cyclic frame phase is easily ambiguous.
Precommitted pass requires 220ms 2/2, 105ms >=3/4, strong pilot,
visible RF and same-recording OFF baseline. No 48ms pass claim.
READ ONLY, never opens serial/SDR or writes RFIC.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.signal import butter,sosfiltfilt
from k6_tx_tone_rf_analyze import demod_raw,FS_PROC
from k6_tx16a_subaudio_rf_analyze import FIRST_S,LAST_S,detect_pa_rise
from k6_tx16f_raw_dcs_rf_analyze import BAUD,WORDS,bits,score_one_segment

INTRO_OFF_S=.040
END_OFF_S=.060
DURATIONS=(.240,.220,.220,.105,.105,.105,.105,.048,.048,.048,.048)
EXPECT=(0,1,2,1,2,1,2,1,2,1,2)
DECIMATION=32
FS2=FS_PROC//DECIMATION
LIMITS=dict(min_pa_duration_s=1.36,
            minimum_source_on_off_ratio=3.,
            minimum_pilot_correlation=.48,
            full_min_correlation=.40,
            full_min_margin=.08,
            full_required=2,
            partial105_min_correlation=.32,
            partial105_min_margin=.05,
            partial105_required=3)

def layout(onset):
    first=(onset,onset+INTRO_OFF_S)
    st=[];t=first[1]
    for dur in DURATIONS:st.append((t,t+dur));t+=dur
    return first,st,(t,t+END_OFF_S)

def score_f(f,onset,*,origin=FIRST_S,fs=FS_PROC):
    if fs!=FS_PROC:raise ValueError("fixed SDR discriminator input sample rate")
    sos=butter(4,[18.,360.],btype="bandpass",fs=fs,output="sos")
    y=sosfiltfilt(sos,np.asarray(f,float))[::DECIMATION]
    t=origin+np.arange(len(y))/FS2
    before,regions,after=layout(onset)
    def seg(a,b,trim):
        m=(t>=a+trim)&(t<b-trim)
        if m.sum()<22:raise ValueError("insufficient samples for timing region")
        return y[m],t[m]
    off0,_=seg(*before,trim=.006)
    off1,_=seg(*after,trim=.006)
    off_rms=float(np.median([np.std(off0),np.std(off1)]))
    active=[]
    for j,(a,b) in enumerate(regions):
        # Short 48ms dwell, keep only central >=24ms.
        trim=.020 if DURATIONS[j]>=.2 else (.013 if DURATIONS[j]>.07 else .009)
        yy,tt=seg(a,b,trim=trim)
        active.append((yy,tt,float(np.std(yy))))
    ratio=float(np.median([p[2] for p in active])/max(off_rms,1e-7))
    winner=None
    for order in ("lsb","msb"):
        for sign in (-1,1):
            score=score_one_segment(active[0][0],active[0][1],
                                    bits(WORDS[0],order),False,sign)
            if winner is None or score["correlation"]>winner["correlation"]:
                winner=dict(order=order,sign=sign,**score)
    results=[]
    for j,(x,tx,rms) in enumerate(active):
        cand=[]
        for w in WORDS:
            q=score_one_segment(x,tx,bits(w,winner["order"]),False,winner["sign"])
            cand.append(dict(word=hex(w),**q))
        cand=sorted(cand,key=lambda v:v["correlation"],reverse=True)
        expected=next(v for v in cand if v["word"]==hex(WORDS[EXPECT[j]]))
        competing=max(v["correlation"] for v in cand if v is not expected)
        results.append(dict(
            state=j,programmed_dwell_ms=round(DURATIONS[j]*1000,1),
            nominal_available_bits=float(DURATIONS[j]*BAUD),
            expected_word=hex(WORDS[EXPECT[j]]),
            winning_word=cand[0]["word"],
            correct=bool(cand[0]["word"]==hex(WORDS[EXPECT[j]])),
            expected_correlation=float(expected["correlation"]),
            correct_minus_best_alternative_margin=float(
                expected["correlation"]-competing),
            winner_cycle_phase_bits=float(cand[0]["code_phase_bits"]),
            mean_bandpass_ac_rms_hz=rms,
            candidates=cand,
            category=("pilot" if j==0 else
                      ("full" if j<3 else ("partial_105ms" if j<7 else "rapid_48ms_exploratory"))),
        ))
    return dict(pilot=winner,states=results,actual_on_off_rms_ratio=ratio,
                off_reference_rms_hz=off_rms,
                fixed_source_baud=BAUD,
                caveat="48ms ~6.5bits: free frame phase makes word ID weak; diagnostic only")

def evaluate(scored,pa):
    states=scored["states"]
    def qualified(row,mincorr,minmargin):
        return bool(row["correct"] and row["expected_correlation"]>=mincorr
                    and row["correct_minus_best_alternative_margin"]>=minmargin)
    full=[qualified(v,LIMITS["full_min_correlation"],
                    LIMITS["full_min_margin"]) for v in states[1:3]]
    medium=[qualified(v,LIMITS["partial105_min_correlation"],
                      LIMITS["partial105_min_margin"]) for v in states[3:7]]
    fast=[bool(v["correct"]) for v in states[7:11]]
    pilot_ok=states[0]["expected_correlation"]>=LIMITS["minimum_pilot_correlation"]
    physical=bool(pa["pa_duration_s"]>=LIMITS["min_pa_duration_s"] and
                  scored["actual_on_off_rms_ratio"]>=LIMITS["minimum_source_on_off_ratio"])
    verified=bool(physical and pilot_ok and
                  sum(full)==LIMITS["full_required"] and
                  sum(medium)>=LIMITS["partial105_required"])
    return dict(verdict=("live_raw23_updates_at_105ms_qualified" if verified else
                         ("raw23_rf_present_but_105ms_unverified" if physical else
                          "no_qualified_raw23_rf")),
                pilot_qualified=bool(pilot_ok),rf_and_audio_present=physical,
                full_220ms_correct=int(sum(full)),
                full_220ms_total=2,
                partial_105ms_correct=int(sum(medium)),
                partial_105ms_total=4,
                rapid_48ms_correct_exploratory=int(sum(fast)),
                rapid_48ms_total_exploratory=4,
                fast_48ms_NOT_in_acceptance_criteria=True,
                predeclared_limits=LIMITS,
                continuous_unframed_binary_stream_not_yet_proven=True,
                arbitrary_RF_IQ_not_proven=True)

def analyze_file(path):
    f,mag=demod_raw(path,early_s=FIRST_S,late_s=LAST_S)
    pa=detect_pa_rise(mag)
    scores=score_f(f,pa["pa_rise_s"])
    verdict=evaluate(scores,pa)
    with path.open("rb") as fp:digest=hashlib.file_digest(fp,"sha256").hexdigest()
    return dict(study="TX16G dynamic raw 23-bit REG08 word update at multiple dwell rates",
                source_rf_iq=str(path),source_rf_iq_sha256=digest,
                offline_read_only=True,RF_audio_discriminator_not_raw_complex_IQ=True,
                rf=pa,source_update_scores=scores,qualification=verdict)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--iq",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    args=p.parse_args(argv)
    if args.out.exists():p.error("refuse overwrite")
    report=analyze_file(args.iq)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(report,indent=2)+"\n")
    print("TX16G",report["qualification"]["verdict"],"full",
          report["qualification"]["full_220ms_correct"],"/2; partial",
          report["qualification"]["partial_105ms_correct"],"/4; 48ms exploratory",
          report["qualification"]["rapid_48ms_correct_exploratory"],"/4")
    for r in report["source_update_scores"]["states"]:
        print("state",r["state"],r["programmed_dwell_ms"],"ms",
              "want",r["expected_word"],"best",r["winning_word"],
              "corr",round(r["expected_correlation"],3),
              "margin",round(r["correct_minus_best_alternative_margin"],3))
    print("saved",args.out)

if __name__=="__main__":main()
