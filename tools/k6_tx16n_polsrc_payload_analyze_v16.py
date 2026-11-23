#!/usr/bin/env python3
"""Offline TX16N v16 held-out N0CALL73 payload scorer; opens saved IQ only."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import uniform_filter1d
from scipy.signal import butter,sosfiltfilt

from k6_tx_tone_rf_analyze import demod_raw,FS_PROC
from k6_tx16a_subaudio_rf_analyze import FIRST_S,LAST_S
from k6_tx16f_raw_dcs_rf_analyze import BAUD,bits,score_one_segment

MESSAGE=b"N0CALL73"
PAYLOAD_BITS=tuple((b>>i)&1 for b in MESSAGE for i in reversed(range(8)))
PREAMBLE_BITS=tuple([1,0]*12)
SYNC_BITS=(1,1,0,1,0,1,0,1,1,0,0,1,0,0,1,0)
INTRO_S=.040
PILOT_S=.200
CONTROL_S=.240
SYMBOL_US=2915
PAYLOAD_SCHEDULE_S=1.200
PERIOD_RANGE_S=(.0029,.0036)
PHASE_RANGE_S=.012
LIMITS={
    "minimum_pa_duration_s":.70,
    "pilot_min_normalized_corr":.48,
    "minimum_control_level_separation_hz":500.,
    "maximum_control_repeat_spread_fraction":.20,
    "minimum_preamble_correlation":.55,
    "accepted_symbol_period_s":[.00305,.00340],
    "maximum_payload_bit_errors":0,
}

def detect_pa_rise(magnitude,*,fs=FS_PROC,origin=FIRST_S):
    """TX16N-length PA interval detector; thresholds fixed by the protocol."""
    magnitude=np.asarray(magnitude,dtype=float)
    smooth=uniform_filter1d(magnitude,size=int(.006*fs))
    noise=float(np.quantile(smooth[:int(.065*fs)],.90))
    peak=float(np.quantile(smooth,.96))
    if peak<max(1.5,noise*4):raise ValueError("no resolved RF carrier above SDR noise")
    threshold=max(1.5,noise*4,peak*.18)
    yes=(smooth>threshold).astype(np.int8)
    integ=uniform_filter1d(yes.astype(float),size=max(1,int(.03*fs)))
    indices=np.flatnonzero(integ>.92)
    if len(indices)<int(.65*fs):raise ValueError("RF occupied interval too short")
    first=max(0,int(indices[0]-.015*fs));last=min(len(magnitude)-1,int(indices[-1]+.015*fs))
    length=(last-first)/fs
    if not LIMITS["minimum_pa_duration_s"]<=length<1.8:
        raise ValueError(f"RF interval outside frozen TX16N range: {length:.3f}s")
    return dict(pa_rise_s=float(origin+first/fs),pa_fall_s=float(origin+last/fs),
        pa_duration_s=float(length),noise_magnitude_p90=noise,
        carrier_magnitude_p96=peak,ratio_carrier_to_noise=float(peak/max(noise,1e-6)),
        magnitude_threshold=float(threshold))

def _mean_at(y,t,center,width=.0008):
    m=(t>=center-width/2)&(t<center+width/2)
    if int(m.sum())<12:raise ValueError("insufficient RF samples in symbol window")
    return float(np.mean(y[m]))

def _find_preamble(y,t,expected,polarity,training_bits=PREAMBLE_BITS):
    offsets=np.arange(-PHASE_RANGE_S,PHASE_RANGE_S+.00005,.0001)
    periods=np.arange(PERIOD_RANGE_S[0],PERIOD_RANGE_S[1]+.000025,.00005)
    signs=(np.asarray(training_bits,dtype=float)*2-1)*polarity
    best=None
    for period in periods:
        centers=expected+offsets[:,None]+(np.arange(len(signs))+.5)[None,:]*period
        vals=np.empty(centers.shape)
        for j in range(len(signs)):
            # Interpolation at the center keeps this bounded fit fast; the
            # wider fixed integration is reserved for held-out payload bits.
            vals[:,j]=np.interp(centers[:,j],t,y)
        centered=vals-vals.mean(axis=1,keepdims=True)
        den=np.sqrt(np.sum(centered**2,axis=1)*np.sum(signs**2))
        corr=np.divide(centered@signs,den,out=np.zeros_like(den),where=den>0)
        i=int(np.argmax(corr))
        if best is None or corr[i]>best["correlation"]:
            best=dict(start_s=float(expected+offsets[i]),period_s=float(period),
                      correlation=float(corr[i]),
                      training_mean_span_hz=float(np.ptp(vals[i])))
    return best

def _find_training(y,t,expected,polarity):
    return _find_preamble(y,t,expected,polarity,SYNC_BITS)

def score_f(f,pa_on,*,origin=FIRST_S,fs=FS_PROC):
    if fs!=FS_PROC:raise ValueError("requires fixed 64ks/s discriminator")
    f=np.asarray(f,float); t=origin+np.arange(len(f))/fs
    y=sosfiltfilt(butter(4,650.,btype="lowpass",fs=fs,output="sos"),f)
    # Fixed DCS023 pilot region; controls and payload cannot train its code.
    pilot_a=pa_on+INTRO_S
    pilot_b=pilot_a+PILOT_S
    tone=sosfiltfilt(butter(4,[18.,360.],btype="bandpass",fs=fs,output="sos"),f)[::32]
    dt=origin+np.arange(len(tone))*32/fs
    pm=(dt>=pilot_a+.016)&(dt<pilot_b-.018)
    trained=None
    for order in ("lsb","msb"):
        for sign in (-1,1):
            v=score_one_segment(tone[pm],dt[pm],bits(0x763813,order),False,sign)
            if trained is None or v["correlation"]>trained["correlation"]:
                trained=dict(order=order,sign=sign,**v)
    ctr=[]
    controls_start=pilot_b
    for i,b in enumerate((1,0,1,0)):
        # Center of each 100ms control, with wide margins against switching.
        center=controls_start+i*(CONTROL_S+.00021)+.120
        m=(t>=center-.100)&(t<center+.100)
        ctr.append(dict(bit=b,center_s=float(center),mean_fm_hz=float(np.mean(y[m]))))
    zero=float(np.mean([r["mean_fm_hz"] for r in ctr if r["bit"]==0]))
    one=float(np.mean([r["mean_fm_hz"] for r in ctr if r["bit"]==1]))
    delta=one-zero; threshold=(one+zero)/2
    rep0=abs(ctr[1]["mean_fm_hz"]-ctr[3]["mean_fm_hz"])
    rep1=abs(ctr[0]["mean_fm_hz"]-ctr[2]["mean_fm_hz"])
    spread=max(rep0,rep1)/max(abs(delta),1e-9)
    # The control levels resolve which signal sign represents source bit 1.
    sync_start=pa_on+PAYLOAD_SCHEDULE_S+len(PREAMBLE_BITS)*SYMBOL_US/1e6
    pre=_find_training(y,t,sync_start,1. if delta>0 else -1.)
    pre["training_polarity_sign"]=1. if delta>0 else -1.
    payload=[]
    for i,expected in enumerate(PAYLOAD_BITS):
        center=pre["start_s"]+(len(SYNC_BITS)+i+.5)*pre["period_s"]
        mean=_mean_at(y,t,center,.0008)
        decoded=int(mean>threshold) if delta>0 else int(mean<threshold)
        payload.append(dict(index=i,expected_bit=expected,decoded_bit=decoded,
                            correct=decoded==expected,center_s=float(center),
                            mean_fm_hz=mean,threshold_margin_hz=float(mean-threshold)))
    db=[x["decoded_bit"] for x in payload]
    decoded=bytes(sum(db[i+j]<<(7-j) for j in range(8)) for i in range(0,len(PAYLOAD_BITS),8))
    errors=sum(not x["correct"] for x in payload)
    return dict(message_ascii=MESSAGE.decode(),message_hex=MESSAGE.hex(),
        expected_bits="".join(map(str,PAYLOAD_BITS)),decoded_ascii="".join(chr(x) if 32<=x<127 else "." for x in decoded),
        decoded_hex=decoded.hex(),decoded_bits="".join(map(str,db)),exact_message=decoded==MESSAGE,
        payload_bit_errors=int(errors),payload_bits=len(PAYLOAD_BITS),bit_error_rate=errors/len(PAYLOAD_BITS),
        pilot=trained,controls=ctr,FM_zero_mean_hz=zero,FM_one_mean_hz=one,
        FM_level_separation_hz=float(abs(delta)),FM_one_minus_zero_hz=float(delta),
        threshold_hz=float(threshold),control_repeat_spread_fraction=float(spread),
        preamble=pre,payload=payload,payload_training_excluded=True,
        fixed_source_delay_us=SYMBOL_US,training_bits=list(SYNC_BITS),training_near_payload=True)

def qualify(score,pa):
    c=LIMITS;s=score
    controls=(s["FM_level_separation_hz"]>=c["minimum_control_level_separation_hz"] and
              s["control_repeat_spread_fraction"]<=c["maximum_control_repeat_spread_fraction"])
    pilot=s["pilot"]["correlation"]>=c["pilot_min_normalized_corr"]
    period=c["accepted_symbol_period_s"]
    timing=(period[0]<=s["preamble"]["period_s"]<=period[1] and
            s["preamble"]["correlation"]>=c["minimum_preamble_correlation"])
    carrier=pa["pa_duration_s"]>=c["minimum_pa_duration_s"]
    exact=s["exact_message"] and s["payload_bit_errors"]==0
    ok=bool(controls and pilot and timing and carrier and exact)
    return dict(verdict="payload_recovered_via_REG51_polarity_FM" if ok else
        ("RF_levels_and_timing_verified_payload_unqualified" if controls and timing and carrier else
         "no_qualified_TX16N_RF_payload"),qualified=ok,
        exact_message_recovered=bool(exact),payload_bits_correct=len(PAYLOAD_BITS)-s["payload_bit_errors"],
        payload_bits_total=len(PAYLOAD_BITS),controls_qualified=bool(controls),pilot_qualified=bool(pilot),
        preamble_timing_qualified=bool(timing),carrier_qualified=bool(carrier),
        arbitrary_complex_RF_IQ_not_demonstrated=True,statistical_BER_not_established=True,
        fixed_criteria=c)

def analyze_file(path):
    f,mag=demod_raw(path,early_s=FIRST_S,late_s=LAST_S)
    pa=detect_pa_rise(mag); score=score_f(f,pa["pa_rise_s"]); q=qualify(score,pa)
    with Path(path).open("rb") as fp:digest=hashlib.file_digest(fp,"sha256").hexdigest()
    return dict(study="TX16N v16 N0CALL73 payload via REG51 polarity FM plus stop guard",iq_path=str(path),
        iq_sha256=digest,read_only=True,rf=pa,score=score,qualification=q)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--iq",required=True,type=Path);p.add_argument("--out",required=True,type=Path)
    a=p.parse_args(argv)
    if a.out.exists():p.error("refuse to overwrite receiver report")
    r=analyze_file(a.iq);a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(r,indent=2)+"\n")
    s=r["score"];q=r["qualification"]
    print("TX16N",q["verdict"],s["decoded_ascii"],s["payload_bit_errors"],
          "errors /",s["payload_bits"],
          "period",round(s["preamble"]["period_s"]*1000,3),"ms")
    print("saved",a.out)
if __name__=="__main__":main()
