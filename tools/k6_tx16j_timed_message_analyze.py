# TX16J new prospective message with firmware scheduling correction:
# delay_us(19400) + independently RF-estimated ~605us/write overhead
# yields ~20ms effective wall-clock source-bit dwell. This receiver
# deliberately retains original TX16I fixed nominal 20ms bit windows.
#!/usr/bin/env python3
"""TX16J: offline IQ proof of chosen 40-bit "RADIO" NRZ FM message.

The radio changes REG08 between raw 23-bit all-0 and all-1 words
every 20ms, under one PA-on lease. 134.4bps DCS clock still runs
internally, but a constant-bit raw word should produce phase-independent
frequency polarity. Controls 1,0,1,0 (each 95ms) alone train
discriminator polarity and level thresholds; no heldout message
calibration. Each of 40 RF bit intervals is decoded by its fixed
10ms middle sample mean. Pilot DCS023 and RF carrier separately qualify.
All predeclared before physical RF; immutable report outputs.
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
from k6_tx16f_raw_dcs_rf_analyze import (
    BAUD,bits,score_one_segment,
)

MESSAGE=b"RADIO"
PAYLOAD_BITS=tuple((b>>i)&1 for b in MESSAGE for i in reversed(range(8)))
assert len(PAYLOAD_BITS)==40
PILOT_WORD=0x763813
BIT0=0x000000
BIT1=0x7fffff
INTRO_S=.040
PILOT_S=.200
CTRL_S=.095
BIT_S=.020
TAIL_S=.060
CONTROL_BITS=(1,0,1,0)
LIMITS={
    "min_pa_s":1.46,
    "pilot_min_normalized_corr":.48,
    "min_control_mean_deviation_hz":130.,
    "max_control_repeat_spread_fraction":.30,
    "max_payload_bit_errors_for_exact_message":0,
}
def windows(pa_on):
    pilot=(pa_on+INTRO_S,pa_on+INTRO_S+PILOT_S)
    t=pilot[1]
    controls=[]
    for bit in CONTROL_BITS:
        controls.append((t,t+CTRL_S,bit))
        t+=CTRL_S
    payload=[]
    for bit in PAYLOAD_BITS:
        payload.append((t,t+BIT_S,bit))
        t+=BIT_S
    return pilot,controls,payload,(t,t+TAIL_S)

def measure(y,t,a,b,start_margin,end_margin):
    mask=(t>=a+start_margin)&(t<b-end_margin)
    if int(mask.sum())<150:raise ValueError("truncated source interval")
    return float(np.mean(y[mask])),int(mask.sum())

def score_f(f,pa_on,*,origin=FIRST_S,fs=FS_PROC):
    if fs!=FS_PROC:raise ValueError("only fixed 64k receiver discriminator")
    f=np.asarray(f,float)
    t=origin+np.arange(len(f))/fs
    # Remove SDR instantaneous-frequency noise without highpass;
    # FM symbol DC offsets must survive constant 23bit words.
    y=sosfiltfilt(butter(4,260.,btype="lowpass",fs=fs,output="sos"),f)
    pilot,controls,sections,end=windows(pa_on)
    # Separate fixed 18-360Hz waveform on standard 23-bit pilot.
    tone=sosfiltfilt(butter(4,[18.,360.],btype="bandpass",fs=fs,output="sos"),f)[::32]
    dt=origin+np.arange(len(tone))*32/fs
    pmask=(dt>=pilot[0]+.016)&(dt<pilot[1]-.018)
    if pmask.sum()<250:raise ValueError("pilot under-sampled")
    trained=None
    for orientation in ("lsb","msb"):
        for sign in (-1,1):
            val=score_one_segment(tone[pmask],dt[pmask],bits(PILOT_WORD,orientation),
                                  False,sign)
            if trained is None or val["correlation"]>trained["correlation"]:
                trained=dict(order=orientation,sign=sign,**val)
    ctrl=[]
    for a,b,bit in controls:
        m,n=measure(y,t,a,b,.022,.017)
        ctrl.append(dict(source_bit=bit,start_s=a,mean_fm_hz=m,n_samples=n))
    zero=np.mean([c["mean_fm_hz"] for c in ctrl if c["source_bit"]==0])
    one=np.mean([c["mean_fm_hz"] for c in ctrl if c["source_bit"]==1])
    level_diff=float(one-zero)
    control_split=abs(level_diff)
    span_zero=abs(ctrl[1]["mean_fm_hz"]-ctrl[3]["mean_fm_hz"])
    span_one=abs(ctrl[0]["mean_fm_hz"]-ctrl[2]["mean_fm_hz"])
    repeat_spread=max(span_zero,span_one)/max(control_split,1e-9)
    threshold=(zero+one)/2.0

    payload=[]
    for idx,(a,b,expected) in enumerate(sections):
        mean,n=measure(y,t,a,b,.006,.004)
        recovered=int(mean>threshold) if level_diff>0 else int(mean<threshold)
        payload.append(dict(index=idx,start_s=a,
                            programmed_bit=expected,decoded_bit=recovered,
                            recovered_correct=(recovered==expected),
                            discriminator_mean_hz=mean,
                            threshold_offset_hz=float(mean-threshold),
                            n_samples=n))
    decoded_bits=[v["decoded_bit"] for v in payload]
    bts=bytes(sum(decoded_bits[i+j]<<(7-j) for j in range(8))
              for i in range(0,len(decoded_bits),8))
    err=sum(not row["recovered_correct"] for row in payload)
    return dict(
        pilot=trained,
        original_message_ascii=MESSAGE.decode("ascii"),
        original_message_hex=MESSAGE.hex(),
        original_message_bits="".join(map(str,PAYLOAD_BITS)),
        decoded_message_printable="".join(chr(z) if 32<=z<=126 else "." for z in bts),
        decoded_message_hex=bts.hex(),
        decoded_message_bits="".join(map(str,decoded_bits)),
        decoded_bytes_exact=(bts==MESSAGE),
        payload_bit_errors=int(err),
        payload_bits=len(payload),
        bit_error_rate=err/len(payload),
        FM_control_level_zero_hz=float(zero),
        FM_control_level_one_hz=float(one),
        FM_control_separation_hz=control_split,
        FM_control_one_minus_zero_hz=level_diff,
        max_repeated_control_spread_fraction=float(repeat_spread),
        receiver_threshold_hz=float(threshold),
        pilot_only_and_control_only_training=True,
        payload=payload,control_windows=ctrl,
        fixed_payload_dwell_ms=BIT_S*1000,
    )

def qualify(score,pa):
    c=LIMITS
    strength=(score["FM_control_separation_hz"]>=c[
        "min_control_mean_deviation_hz"])
    repeat=(score["max_repeated_control_spread_fraction"]<=c[
        "max_control_repeat_spread_fraction"])
    pilot_ok=score["pilot"]["correlation"]>=c["pilot_min_normalized_corr"]
    pa_ok=pa["pa_duration_s"]>=c["min_pa_s"]
    message=score["decoded_bytes_exact"] and score["payload_bit_errors"]==0
    success=bool(strength and repeat and pilot_ok and pa_ok and message)
    return dict(verdict=("exact_40bit_FLUX_message_recovered_from_raw_DCS_NRB"
                         if success else
                         ("RF_symbol_levels_verified_but_payload_unqualified"
                          if strength and repeat and pa_ok else
                          "no_qualified_binary_RF_symbol_levels")),
                exact_message_recovered=success,chosen_message="RADIO",
                control_source_levels_verified=bool(strength and repeat),
                pilot_qualified=bool(pilot_ok),carrier_qualified=bool(pa_ok),
                payload_bits_correct=40-score["payload_bit_errors"],
                payload_bits_total=40,
                nominal_user_payload_rate_bps=1/BIT_S,
                pilot_controls_excluded_from_payload_training=True,
                frozen_thresholds=LIMITS,
                DCS_clock_retained_but_raw_data_words_all_zero_or_one=True,
                direct_arbitrary_complex_RF_IQ_DAC_not_demonstrated=True)

def analyze_file(path:Path):
    f,mag=demod_raw(path,early_s=FIRST_S,late_s=LAST_S)
    pa=detect_pa_rise(mag)
    scored=score_f(f,pa["pa_rise_s"])
    q=qualify(scored,pa)
    with path.open("rb") as fd:
        digest=hashlib.file_digest(fd,"sha256").hexdigest()
    return dict(study="TX16J serial-controlled 40bit literal payload over raw DCS FM",
                iq_path=str(path),iq_sha256=digest,
                read_only=True,FM_discriminator_symbol_bits_not_RF_IQ=True,
                rf=pa,message_decode=scored,qualification=q)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--iq",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args(argv)
    if args.out.exists():p.error("refuse to overwrite receiver report")
    report=analyze_file(args.iq)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(report,indent=2)+"\n")
    print("TX16J",report["qualification"]["verdict"])
    s=report["message_decode"]
    print("RF control FM Hz zero",round(s["FM_control_level_zero_hz"],2),
          "one",round(s["FM_control_level_one_hz"],2),
          "delta",round(s["FM_control_one_minus_zero_hz"],2))
    print("PAYLOAD",s["decoded_message_printable"],s["decoded_message_hex"],
          "bit errors",s["payload_bit_errors"],"/40",
          "pilot",s["pilot"])
    print("saved",args.out)

if __name__=="__main__":
    main()
