#!/usr/bin/env python3
"""Flux TX16F: offline RF IQ test of NON-Golay raw 23-bit DCS source words.

REG08 sends standard DCS023 pilot then raw 0x2EAA77 and 0x0F4A48,
states. Source schedule after PA rise: 60ms off, 350ms standard 023 normal PILOT, 350ms RAW A normal,
350ms RAW B normal, 350ms RAW A inverted, 60ms off. Constant REG07 DCS 134.4bps.
The pilot ALONE chooses serial word-bit orientation and waveform sign.
Heldout DCS code/polarity is scored with that orientation/sign FIXED.
Per-region cyclic start bit phase is nuisance variable because updating
REG08 may restart the code sequencer. Match candidate correlations
against competing codes and polarities using predeclared thresholds.
Actual RF complex samples -> receiver FM discriminator, not arbitrary RF IQ.
READ-ONLY: NO radio control, no SDR hardware source and no SPI writes.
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

BAUD=134.4
WORDS=(0x763813,0x2eaa77,0x0f4a48)
INTRO_OFF_S=.060
HOLD_S=.350
TAIL_OFF_S=.060
TRIM_S=.027
DECIMATION=32
FS2=FS_PROC//DECIMATION
PHASES=np.arange(0.,23.,.25,dtype=float)
# Expected (code index, physical polarity inverted?)
EXPECT=((0,False),(1,False),(2,False),(1,True))
LIMITS=dict(
    min_carrier_duration_s=1.43,
    min_on_to_off_band_rms_ratio=3.0,
    minimum_pilot_normalized_correlation=.48,
    minimum_heldout_normalized_correlation=.42,
    minimum_heldout_correct_vs_runner_margin=.09,
    required_heldout_correct=3,
)

def golay23(source):
    s=source|0x0800
    r=0;b=1
    for _ in range(12):
        feedback=0 if bool(s&b)==bool(r&2) else 0x0C75
        b<<=1;r>>=1;r^=feedback
    return (s|(r<<11))&0x7fffff

def bits(code,order):
    word=int(code)
    if order not in ("lsb","msb"):raise ValueError(order)
    shifts=range(23) if order=="lsb" else reversed(range(23))
    return np.array([1. if (word>>j)&1 else -1. for j in shifts])

def layout(onset):
    first=(onset,onset+INTRO_OFF_S)
    states=[]
    t=first[1]
    for _ in EXPECT:
        states.append((t,t+HOLD_S));t+=HOLD_S
    return first,states,(t,t+TAIL_OFF_S)

def normalized_correlation(x,templ):
    xx=x-np.mean(x); yy=templ-np.mean(templ)
    return float(np.dot(xx,yy)/(max(np.linalg.norm(xx)*np.linalg.norm(yy),1e-12)))

def score_one_segment(x,t,words,polarity,sign):
    # The serial code may restart at REG08 writes. Search bit cycle
    # start, but NEVER change bitrate or source-bit orientation after
    # learning it from first pilot.
    idx0=t*BAUD
    best=(-1.,0.)
    for phase in PHASES:
        ix=np.floor((idx0+phase)%23).astype(int)
        pred=sign*(-1 if polarity else 1)*words[ix]
        v=normalized_correlation(x,pred)
        if v>best[0]:best=(v,float(phase))
    return dict(correlation=float(best[0]),code_phase_bits=float(best[1]))

def score_f(f,pa_start,*,origin=FIRST_S,fs=FS_PROC):
    if fs!=FS_PROC:raise ValueError("fixed 64-kHz RF discriminator input only")
    sos=butter(4,[18.,360.],btype="bandpass",fs=fs,output="sos")
    y=sosfiltfilt(sos,np.asarray(f,dtype=float))
    y=y[::DECIMATION]
    t=origin+np.arange(len(y),dtype=float)/FS2
    before,states,after=layout(pa_start)
    def getseg(a,b,trim=0.):
        sel=(t>=a+trim)&(t<b-trim)
        if sel.sum()<30:raise ValueError("missing DCS interval")
        return y[sel],t[sel]
    off0,_=getseg(*before,trim=.008)
    off1,_=getseg(*after,trim=.008)
    off_rms=float(np.median([np.std(off0),np.std(off1)]))
    active=[]
    for j,(a,b) in enumerate(states):
        xx,tt=getseg(a,b,trim=TRIM_S)
        active.append((xx,tt,float(np.std(xx))))
    amp_ratio=float(np.median([v[2] for v in active])/max(off_rms,1e-7))

    # Pilot-only orientation and signed deviation. The sign of the
    # RF discriminator and serial code ordering are unknown B-chip
    # conventions. They are FIXED for subsequent heldout states.
    winner=None
    pilot=active[0]
    for order in ("lsb","msb"):
        b=bits(WORDS[0],order)
        for sign in (-1,1):
            s=score_one_segment(pilot[0],pilot[1],b,False,sign)
            if winner is None or s["correlation"]>winner["correlation"]:
                winner=dict(order=order,sign=sign,**s)
    choices={}
    results=[]
    for j,(xx,tt,rms) in enumerate(active):
        candidates=[]
        for codenum in WORDS:
            for inverted in (False,True):
                q=score_one_segment(xx,tt,bits(codenum,winner["order"]),
                                    inverted,winner["sign"])
                candidates.append(dict(code=hex(codenum),
                                       inverted=inverted,**q))
        candidates=sorted(candidates,key=lambda c:c["correlation"],reverse=True)
        expected_code,expected_polarity=EXPECT[j]
        correct=next(v for v in candidates if
                     v["code"]==hex(WORDS[expected_code]) and
                     v["inverted"]==expected_polarity)
        competing=max(v["correlation"] for v in candidates if v is not correct)
        results.append(dict(
            state=j,expected_code=hex(WORDS[expected_code]),
            expected_inverted=expected_polarity,
            measured_bandpass_rms_hz=rms,
            expected_match_correlation=float(correct["correlation"]),
            expected_minus_best_competitor=float(correct["correlation"]-competing),
            top_candidate=candidates[0],
            best_code_and_polarity_correct=bool(
                candidates[0]["code"]==hex(WORDS[expected_code]) and
                candidates[0]["inverted"]==expected_polarity),
            candidate_scores=candidates,
        ))
    return dict(
        pilot_learned_source_convention=winner,
        carrier_FM_bandpass_off_rms_hz=off_rms,
        source_FM_bandpass_median_on_to_off_ratio=amp_ratio,
        states=results,
        serial_rate_bps=BAUD,
        sample_rate_after_filter_hz=FS2,
        expected_source_words=[hex(c) for c in WORDS],
        serial_word_orientations_tested=["lsb","msb"],
        source_CTCSS_gain_word=0x32,
    )

def qualify(score,carrier):
    results=score["states"]
    heldout=results[1:]
    pilot_good=results[0]["expected_match_correlation"]>=LIMITS[
        "minimum_pilot_normalized_correlation"]
    each=[(row["best_code_and_polarity_correct"] and
           row["expected_match_correlation"]>=LIMITS[
               "minimum_heldout_normalized_correlation"] and
           row["expected_minus_best_competitor"]>=LIMITS[
               "minimum_heldout_correct_vs_runner_margin"])
          for row in heldout]
    present=bool(score["source_FM_bandpass_median_on_to_off_ratio"]>=
                 LIMITS["min_on_to_off_band_rms_ratio"] and
                 carrier["pa_duration_s"]>=LIMITS["min_carrier_duration_s"])
    passed=bool(present and pilot_good and
                sum(each)>=LIMITS["required_heldout_correct"])
    return dict(
        verdict=("raw_non_golay_dcs23_and_polarity_verified" if passed else
                 ("dcs_fm_present_but_raw_bits_unverified" if present else
                  "no_qualified_raw_dcs_fm_transmission")),
        dcs_source_RF_energy_present=present,
        pilot_codeword_signed_template_verified=pilot_good,
        heldout_codeword_and_polarity_correct=int(sum(each)),
        total_heldout_codeword_and_polarity=3,
        precommitted_limits=LIMITS,
        raw_23bit_serializer_not_continuously_streamed_arbitrary_bits=True,
        rf_carrier_iq_dac_demonstrated=False,
    )

def analyze_file(path:Path):
    fm,mag=demod_raw(path,early_s=FIRST_S,late_s=LAST_S)
    carrier=detect_pa_rise(mag)
    score=score_f(fm,carrier["pa_rise_s"])
    verdict=qualify(score,carrier)
    with path.open("rb") as fd: digest=hashlib.file_digest(fd,"sha256").hexdigest()
    return dict(study="TX16F non-Golay raw 23-bit DCS serializer RF test",
                offline_read_only=True,source_rf_iq=str(path),
                source_rf_iq_sha256=digest,RF_demod_audio_bits_not_carrier_iq=True,
                no_direct_arbitrary_baseband_dac_claim=True,
                carrier=carrier,bitstream=score,qualification=verdict)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--iq",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    a=p.parse_args(argv)
    if a.out.exists():p.error("output exists, will not overwrite")
    report=analyze_file(a.iq);a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(report,indent=2)+"\n")
    q=report["qualification"]
    print("TX16F",q["verdict"],
          "RF-FM present",q["dcs_source_RF_energy_present"],
          "heldout",q["heldout_codeword_and_polarity_correct"],"/3")
    for row in report["bitstream"]["states"]:
        print("state",row["state"],row["expected_code"],
              "inv",row["expected_inverted"],
              "best",row["top_candidate"]["code"],
              row["top_candidate"]["inverted"],
              "score",round(row["expected_match_correlation"],3),
              "margin",round(row["expected_minus_best_competitor"],3))
    print("saved",a.out)

if __name__=="__main__":main()
