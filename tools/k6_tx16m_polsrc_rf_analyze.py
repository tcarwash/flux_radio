#!/usr/bin/env python3
"""TX16M: read-only test of DCS REG51 one-register polarity-toggle FM bandwidth.

Constant raw DCS word 0x7FFFFF, REG51 normal 0x8032 and inverted
0xA032. Four long normal/inverted controls, then 12 symbols at 10ms,
20 at 5ms, 24 at 2.5ms, 32 at 1.25ms (alternating). RF PA held on.

This is a **spectrum/transition-rate** experiment, not a payload BER
or actual requested FM IQ constellation. The four burst frequency
windows permit source-write and key-check overhead. The 1.25ms burst
is exploratory, not needed for a positive verdict. No hardware access.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np

from k6_tx_tone_rf_analyze import demod_raw,FS_PROC
from k6_tx16a_subaudio_rf_analyze import FIRST_S,LAST_S,detect_pa_rise

OFF_START=.060
CONTROL_DUR=.160
OFF_END=.060
N_BURST=(12,20,24,32)
SOURCE_DELAY=(.010,.005,.0025,.00125)
BURST_BANDS=((44.,53.),(89.,107.),(165.,215.),(300.,430.))
BURST_TRIM=(.011,.010,.007,.006)
LIMITS=dict(
    minimum_pa_duration_s=1.03,
    min_control_normal_inverted_separation_hz=500.,
    max_control_repeat_fraction=.20,
    positive_burst_10ms_min_deviation_hz=100.,
    positive_burst_5ms_min_deviation_hz=80.,
    positive_burst_2p5ms_min_deviation_hz=45.,
    positive_burst_to_control_ratio=4.0,
    positive_burst_2p5ms_to_control_ratio=3.0,
)
# Constraining each search band in advance avoids posthoc searches for
# unrelated RFI or receiver noise with arbitrary peak frequency.


def layout(pa_on):
    off0=(pa_on,pa_on+OFF_START)
    t=off0[1]
    ctrl=[]
    for i in range(4):
        ctrl.append((t,t+CONTROL_DUR,i%2==0));t+=CONTROL_DUR
    burst=[]
    for n,d in zip(N_BURST,SOURCE_DELAY):
        burst.append((t,t+n*d,n,d));t+=n*d
    return off0,ctrl,burst,(t,t+OFF_END)


def spectrum_peak(x,t,lo,hi):
    v=np.asarray(x,float)
    if len(v)<300:raise ValueError("insufficient discriminator samples")
    v=v-np.mean(v)
    grid=np.arange(lo,hi+.01,.5)
    amp=np.array([2*abs(np.mean(v*np.exp(-2j*np.pi*hz*t)))
                  for hz in grid])
    best=int(np.argmax(amp))
    return dict(peak_hz=float(grid[best]),deviation_hz=float(amp[best]))


def analyze_f(f,pa_on,*,fs=FS_PROC,origin=FIRST_S):
    if fs!=FS_PROC:raise ValueError("fixed complex-RF FM discriminator 64ks/s")
    t=origin+np.arange(len(f))/fs
    off,control,bursts,end=layout(pa_on)
    def segment(a,b,margin):
        sel=(t>=a+margin)&(t<b-margin)
        if sel.sum()<300:raise ValueError("missing source window")
        return np.asarray(f[sel],float),t[sel]
    ctrl=[]
    for a,b,normal in control:
        values,_=segment(a,b,.022)
        ctrl.append(dict(normal=normal,
                         mean_frequency_hz=float(np.mean(values)),
                         ac_rms_hz=float(np.std(values))))
    normal=float(np.mean([c["mean_frequency_hz"] for c in ctrl if c["normal"]]))
    inverted=float(np.mean([c["mean_frequency_hz"] for c in ctrl if not c["normal"]]))
    delta=normal-inverted
    repeat=max(abs(ctrl[0]["mean_frequency_hz"]-ctrl[2]["mean_frequency_hz"]),
               abs(ctrl[1]["mean_frequency_hz"]-ctrl[3]["mean_frequency_hz"]))
    repeat_fraction=float(repeat/max(abs(delta),1e-7))
    result=[]
    for k,((a,b,n,d),band,trim) in enumerate(zip(bursts,BURST_BANDS,BURST_TRIM)):
        xx,tt=segment(a,b,trim)
        source=spectrum_peak(xx,tt,*band)
        ref=[]
        for ca,cb,_ in control:
            bx,bt=segment(ca,cb,.022)
            ref.append(spectrum_peak(bx,bt,*band)["deviation_hz"])
        background=float(np.median(ref))
        ratio=float(source["deviation_hz"]/max(background,1e-7))
        result.append(dict(
            burst_index=k,programmed_delay_us=int(d*1e6),
            transmitted_toggles=n,
            nominal_squarewave_hz=1/(2*d),
            frequency_search_hz=list(band),
            receiver_window_start_s=a+trim,
            receiver_window_end_s=b-trim,
            control_reference_fm_deviation_hz=background,
            signal_to_control_reference_ratio=ratio,
            **source))
    return dict(
        normal_mean_fm_hz=normal,
        inverted_mean_fm_hz=inverted,
        signed_FM_level_difference_hz=float(delta),
        control_repeat_fraction=repeat_fraction,
        controls=ctrl,bursts=result,
        source_changes_REG51_only_during_bursts=True,
        REG08_source_word_unchanged_after_initialization=True,
    )


def qualify(s,pa):
    controlled=bool(
        pa["pa_duration_s"]>=LIMITS["minimum_pa_duration_s"]
        and abs(s["signed_FM_level_difference_hz"])>=LIMITS["min_control_normal_inverted_separation_hz"]
        and s["control_repeat_fraction"]<=LIMITS["max_control_repeat_fraction"])
    thresholds=(
        (LIMITS["positive_burst_10ms_min_deviation_hz"],LIMITS["positive_burst_to_control_ratio"]),
        (LIMITS["positive_burst_5ms_min_deviation_hz"],LIMITS["positive_burst_to_control_ratio"]),
        (LIMITS["positive_burst_2p5ms_min_deviation_hz"],LIMITS["positive_burst_2p5ms_to_control_ratio"]),
        (45.,3.),
    )
    good=[]
    for row,(amplitude,ratio) in zip(s["bursts"],thresholds):
        good.append(bool(row["deviation_hz"]>=amplitude and
                         row["signal_to_control_reference_ratio"]>=ratio))
    # The fourth 1.25ms stage is explicitly exploratory, not part of
    # any successful claim. Each of the first 3 tiers independently
    # records a pass/fail.
    verdict="polarity_FM_toggle_through_2p5ms_verified" if controlled and all(good[:3]) else (
        "polarity_two_level_FM_verified_but_burst_rate_unproven" if controlled else
        "no_qualified_dcs_polarity_RF")
    return dict(
        verdict=verdict,physical_and_static_controls_qualified=controlled,
        spectral_tiers_10_5_2p5ms_qualified=good[:3],
        speculative_1p25ms_spectral_tier_pass=good[3],
        single_register_write_binary_FM_burst_test=True,
        reliable_arbitrary_payload_at_burst_rates_not_proven=True,
        direct_RF_complex_IQ_DAC_not_proven=True,
        predeclared_limits=LIMITS,
    )


def analyze_file(path):
    f,mag=demod_raw(path,early_s=FIRST_S,late_s=LAST_S)
    pa=detect_pa_rise(mag)
    scores=analyze_f(f,pa["pa_rise_s"])
    decision=qualify(scores,pa)
    with path.open("rb") as fp:digest=hashlib.file_digest(fp,"sha256").hexdigest()
    return dict(study="TX16M DCS REG51 signed-polarity FM toggle spectral bandwidth",
                source_iq=str(path),source_iq_sha256=digest,
                read_only=True,source_dcs_raw_word="0x7fffff",
                constant_transmitted_RF_PA=True,
                RF=pa,scores=scores,qualification=decision)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--iq",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    arg=p.parse_args(argv)
    if arg.out.exists():p.error("refuse overwrite")
    data=analyze_file(arg.iq)
    arg.out.parent.mkdir(parents=True,exist_ok=True)
    arg.out.write_text(json.dumps(data,indent=2)+"\n")
    q=data["qualification"]
    print("TX16M verdict",q["verdict"],
          "REG51 polarity level delta",round(data["scores"]["signed_FM_level_difference_hz"],1))
    for r in data["scores"]["bursts"]:
        print("programmed",r["programmed_delay_us"],"us",
              "peak",r["peak_hz"],"Hz",
              "FM deviation",round(r["deviation_hz"],2),
              "control-ref ratio",round(r["signal_to_control_reference_ratio"],2))
    print("saved",arg.out)

if __name__=="__main__":main()
