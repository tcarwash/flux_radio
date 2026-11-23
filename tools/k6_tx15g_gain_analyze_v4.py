#!/usr/bin/env python3
"""Read-only TX-15G v4 RF analysis: 50 Hz internal tone-gain updates."""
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
EVENT_S=.020
TONE_HZ=1091.
LIMITS={"min_pa_duration_s":.90,"max_pa_duration_s":1.40,
        "minimum_pilot_gain_correlation":.90,
        "maximum_pilot_edge_fit_nrmse":.12,
        "max_duplicate_gain60_relative_difference":.15,
        "max_holdout_nrmse_fullscale":.12,
        "max_holdout_absolute_error_fullscale":.22,
        "max_zero_gain_leakage_fullscale":.10,
        "accepted_event_period_s":[.0190,.0215]}

def _tone_envelope(y,t):
    # Mix the known continuous tone to DC, then average a centered 15-ms
    # window. The resulting envelope is phase independent and avoids a
    # massive per-candidate FFT during pilot-only event-clock fitting.
    z=np.asarray(y,float)*np.exp(-2j*np.pi*TONE_HZ*t)
    n=max(3,int(.015*FS_PROC))
    base=uniform_filter1d(z.real,size=n)+1j*uniform_filter1d(z.imag,size=n)
    return 2*np.abs(base)

def _fit_pilot(envelope,t,pa_start):
    # A center-only fit could not resolve clock drift when the smoothing
    # window was shorter than a gain plateau. Fit the pilot's complete
    # envelope edges against a piecewise gain template instead.
    stride=16;ts=t[::stride];obs=envelope[::stride]
    smooth_n=max(3,int(round(.015*FS_PROC/stride)))
    roi=(ts>=pa_start-.025)&(ts<=pa_start+.055+len(PILOT)*.022)
    ts=ts[roi];obs=obs[roi];gains=np.asarray(PILOT,float)
    best=None

    def evaluate(period,offset):
        start=pa_start+offset
        centers=start+(np.arange(len(PILOT))+.5)*period
        vals=np.interp(centers,t,envelope)
        mapping={float(g):float(np.mean(vals[gains==g])) for g in np.unique(gains)}
        idx=np.floor((ts-start)/period).astype(int)
        valid=(idx>=0)&(idx<len(PILOT))
        expected=np.zeros(len(ts),float)
        expected[valid]=np.asarray([mapping[float(PILOT[j])] for j in idx[valid]])
        predicted=uniform_filter1d(expected,size=smooth_n)
        core=valid&(ts>=start+.008)&(ts<start+len(PILOT)*period-.008)
        scale=max(float(np.ptp(obs[core])),1e-9)
        edge_error=float(np.sqrt(np.mean((predicted[core]-obs[core])**2))/scale)
        repeat_groups=[vals[gains==g] for g in np.unique(gains)
                       if np.count_nonzero(gains==g)>1]
        repeat_error=float(np.sqrt(np.mean([
            np.mean((x-np.mean(x))**2) for x in repeat_groups]))/
            max(float(np.ptp(vals)),1e-9))
        corr=float(np.corrcoef(gains,vals)[0,1])
        if not np.isfinite(corr):corr=0.
        return edge_error,repeat_error,corr,vals

    for period in np.arange(.0190,.02151,.0001):
        for offset in np.arange(-.020,.0251,.00025):
            edge,repeat,corr,vals=evaluate(period,offset)
            if corr<.50:continue
            if best is None or edge<best["edge_error"]:
                best=dict(period_s=float(period),offset_from_pa_s=float(offset),
                          edge_error=edge,repeat_error=repeat,
                          correlation=corr,pilot_amplitudes=vals)
    coarse=best
    for period in np.arange(max(.0190,coarse["period_s"]-.00015),
                            min(.0215,coarse["period_s"]+.000151),.000005):
        for offset in np.arange(max(-.020,coarse["offset_from_pa_s"]-.0005),
                                min(.025,coarse["offset_from_pa_s"]+.000501),.000025):
            edge,repeat,corr,vals=evaluate(period,offset)
            if corr<.50:continue
            if edge<best["edge_error"]:
                best=dict(period_s=float(period),offset_from_pa_s=float(offset),
                          edge_error=edge,repeat_error=repeat,
                          correlation=corr,pilot_amplitudes=vals)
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
            and fit["edge_error"]<=LIMITS["maximum_pilot_edge_fit_nrmse"]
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
