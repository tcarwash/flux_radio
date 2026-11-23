#!/usr/bin/env python3
"""Read-only TX-15G RF analysis: internal tone gain to FM deviation."""
from __future__ import annotations
import argparse,hashlib,json
from pathlib import Path
import numpy as np
from scipy.ndimage import uniform_filter1d
from k6_tx_tone_rf_analyze import demod_raw,FS_PROC
from k6_tx16a_subaudio_rf_analyze import FIRST_S,detect_pa_rise

PILOT=(0,60,8,52,16,44,24,36,32,40,48,0,56,20,60,4)
HOLDOUT=(0,60,8,52,16,44,24,36,32,40,48,24,16,56,8,32,
         60,0,40,20,48,12,28,52,4,36,20,56,12,44,28,0)
GAINS=PILOT+HOLDOUT
EVENT_S=.025
TONE_HZ=1091.
LIMITS={"min_pa_duration_s":1.20,"max_pa_duration_s":1.8,
        "minimum_pilot_gain_correlation":.90,
        "max_duplicate_gain60_relative_difference":.15,
        "max_holdout_nrmse_fullscale":.12,
        "max_holdout_absolute_error_fullscale":.22,
        "max_zero_gain_leakage_fullscale":.10,
        "accepted_event_period_s":[.0245,.0270]}

def _tone_envelope(y,t):
    # Mix the known continuous tone to DC, then average a centered 15-ms
    # window. The resulting envelope is phase independent and avoids a
    # massive per-candidate FFT during pilot-only event-clock fitting.
    z=np.asarray(y,float)*np.exp(-2j*np.pi*TONE_HZ*t)
    n=max(3,int(.015*FS_PROC))
    base=uniform_filter1d(z.real,size=n)+1j*uniform_filter1d(z.imag,size=n)
    return 2*np.abs(base)

def _fit_pilot(envelope,t,pa_start):
    best=None
    # PA onset anchors timing; only the fixed first 16 gains select the
    # small RF/firmware scheduling offset and source period.
    for period in np.arange(.0245,.02701,.000025):
        for offset in np.arange(-.003,.0101,.0001):
            vals=np.array([np.interp(pa_start+offset+(i+.5)*period,t,envelope)
                           for i in range(len(PILOT))])
            corr=float(np.corrcoef(np.asarray(PILOT,float),vals)[0,1])
            if not np.isfinite(corr):corr=0.
            repeat_groups=[vals[np.asarray(PILOT)==g] for g in set(PILOT)
                           if np.count_nonzero(np.asarray(PILOT)==g)>1]
            scale=max(float(np.ptp(vals)),1e-9)
            repeat_error=float(np.sqrt(np.mean([
                np.mean((x-np.mean(x))**2) for x in repeat_groups]))/scale)
            if (best is None or repeat_error<best["repeat_error"]-1e-8 or
                (abs(repeat_error-best["repeat_error"])<=1e-8 and corr>best["correlation"])):
                best=dict(period_s=float(period),offset_from_pa_s=float(offset),
                          correlation=corr,repeat_error=repeat_error,
                          pilot_amplitudes=vals)
    return best

def analyze_f(f,mag,*,origin=FIRST_S):
    f=np.asarray(f,float);t=origin+np.arange(len(f))/FS_PROC
    from scipy.signal import butter,sosfiltfilt
    y=sosfiltfilt(butter(4,1800.,btype="lowpass",fs=FS_PROC,output="sos"),f)
    pa=detect_pa_rise(mag,origin=origin)
    envelope=_tone_envelope(y,t)
    fit=_fit_pilot(envelope,t,pa["pa_rise_s"])
    period=fit["period_s"];base=pa["pa_rise_s"]+fit["offset_from_pa_s"]
    amps=[]
    for i,g in enumerate(GAINS):
        value=float(np.interp(base+(i+.5)*period,t,envelope))
        amps.append(dict(index=i,gain=g,amplitude_hz=value,
                         pilot=i<len(PILOT)))
    pilot=np.asarray([x["amplitude_hz"] for x in amps[:len(PILOT)]])
    gains=np.asarray(PILOT,float)
    # Pilot-only monotone interpolation predicts held-out RF response.
    order=np.argsort(gains)
    unique=np.unique(gains[order])
    means=np.array([np.mean(pilot[gains==g]) for g in unique])
    hold_g=np.asarray(HOLDOUT,float)
    predicted=np.interp(hold_g,unique,means)
    observed=np.asarray([x["amplitude_hz"] for x in amps[len(PILOT):]])
    scale=max(float(means[-1]-means[0]),1e-9)
    nrmse=float(np.sqrt(np.mean((observed-predicted)**2))/scale)
    maxerr=float(np.max(np.abs(observed-predicted))/scale)
    g60=np.asarray([pilot[i] for i,g in enumerate(PILOT) if g==60])
    repeat=float(abs(g60[0]-g60[1])/max(np.mean(g60),1e-9))
    pilot_order=np.argsort(unique)
    monotone=bool(np.all(np.diff(means)>=-0.05*scale))
    zero=float(np.mean([x["amplitude_hz"] for x in amps if x["gain"]==0]))
    leakage=zero/max(float(means[-1]),1e-9)
    q=dict(
        qualified=bool(LIMITS["accepted_event_period_s"][0]<=period<=LIMITS["accepted_event_period_s"][1]
            and pa["pa_duration_s"]>=LIMITS["min_pa_duration_s"]
            and pa["pa_duration_s"]<=LIMITS["max_pa_duration_s"]
            and fit["correlation"]>=LIMITS["minimum_pilot_gain_correlation"]
            and fit["repeat_error"]<=.06
            and repeat<=LIMITS["max_duplicate_gain60_relative_difference"]
            and monotone and nrmse<=LIMITS["max_holdout_nrmse_fullscale"]
            and maxerr<=LIMITS["max_holdout_absolute_error_fullscale"]
            and leakage<=LIMITS["max_zero_gain_leakage_fullscale"]),
        pilot_mapping_monotone=monotone,
        gain60_repeat_relative_difference=repeat,
        heldout_normalized_rmse=nrmse,heldout_max_abs_error_fullscale=maxerr,
        zero_gain_leakage_fraction=leakage,limits=LIMITS)
    return dict(study="TX-15G fixed-tone REG70 gain waveform transfer",
        receiver_read_only=True,rf_pa_constant=True,reg40_unchanged=True,
        rf_amplitude_control_demonstrated=False,
        carrier=pa,pilot_fit={k:(v.tolist() if isinstance(v,np.ndarray) else v) for k,v in fit.items()},
        pilot_gain_map=[dict(gain=int(g),mean_amplitude_hz=float(m)) for g,m in zip(unique,means)],
        events=amps,heldout_prediction_hz=predicted.tolist(),
        heldout_observed_hz=observed.tolist(),qualification=q,
        caveat="REG70 shapes internally generated audio-tone FM deviation; it is not PA RF-envelope control.")

def analyze_file(path):
    f,mag=demod_raw(path,early_s=FIRST_S,late_s=2.55)
    r=analyze_f(f,mag)
    with Path(path).open("rb") as fp:r["iq_sha256"]=hashlib.file_digest(fp,"sha256").hexdigest()
    r["iq_path"]=str(path);return r

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--iq",required=True,type=Path);p.add_argument("--out",required=True,type=Path)
    a=p.parse_args(argv)
    if a.out.exists():p.error("refusing to overwrite report")
    r=analyze_file(a.iq);a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(r,indent=2)+"\n")
    print("TX15G qualified",r["qualification"]["qualified"],"pilot r",round(r["pilot_fit"]["correlation"],4),
          "period ms",round(r["pilot_fit"]["period_s"]*1000,3),"heldout NRMSE",round(r["qualification"]["heldout_normalized_rmse"],4))
    print("saved",a.out)
if __name__=="__main__":main()
