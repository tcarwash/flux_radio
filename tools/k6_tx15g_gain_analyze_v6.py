#!/usr/bin/env python3
"""Read-only TX-15G 100 Hz gain-vector scoring using a convolved pilot model."""
from __future__ import annotations
import argparse,hashlib,json
from pathlib import Path
import numpy as np
from scipy.ndimage import uniform_filter1d
from scipy.signal import butter,sosfiltfilt
from k6_tx_tone_rf_analyze import demod_raw,FS_PROC
from k6_tx16a_subaudio_rf_analyze import FIRST_S

PILOT=(0,60,8,52,16,44,24,36,32,40,48,0,56,20,60,4)
HOLDOUT=(0,60,8,52,16,44,24,36,32,40,48,24,16,56,8,32,
         60,0,40,20,48,12,28,52,4,36,20,56,12,44,28,0)
GAINS=PILOT+HOLDOUT
EVENT_S=.010
TONE_HZ=1091.
LIMITS={"min_pa_duration_s":.45,"max_pa_duration_s":.80,
        "accepted_event_period_s":[.009,.011],
        "minimum_pilot_gain_correlation":.90,
        "maximum_pilot_edge_fit_nrmse":.12,
        "max_holdout_nrmse_fullscale":.12,
        "max_holdout_absolute_error_fullscale":.22,
        "max_zero_gain_leakage_fullscale":.10}

def _envelope(y,t):
    # Remove the discriminator DC first. At 100 Hz gain updates a residual
    # carrier-frequency offset otherwise aliases into the narrow tone mix.
    y=np.asarray(y,float)-float(np.median(y))
    z=y*np.exp(-2j*np.pi*TONE_HZ*t)
    # Mix first, then filter the gain envelope baseband. Filtering the
    # discriminator before mixing distorts the fast modulation sidebands.
    sos=butter(6,350.,btype="lowpass",fs=FS_PROC,output="sos")
    z=sosfiltfilt(sos,z.real)+1j*sosfiltfilt(sos,z.imag)
    n=max(3,int(round(.015*FS_PROC)))
    base=uniform_filter1d(z.real,size=n)+1j*uniform_filter1d(z.imag,size=n)
    return 2*np.abs(base)

def _smooth_gain(gains,ts,start,period,window_n):
    idx=np.floor((ts-start)/period).astype(int)
    x=np.zeros(len(ts),float)
    valid=(idx>=0)&(idx<len(gains))
    x[valid]=np.asarray(gains,float)[idx[valid]]
    return uniform_filter1d(x,size=window_n),valid

def _detect_pa(magnitude,origin):
    x=np.asarray(magnitude,float);smooth=uniform_filter1d(x,size=int(.006*FS_PROC))
    noise=float(np.quantile(smooth[:int(.065*FS_PROC)],.90));peak=float(np.quantile(smooth,.96))
    if peak<max(1.5,noise*4):raise ValueError("no resolved conducted RF carrier above SDR noise")
    threshold=max(1.5,noise*4,peak*.18);yes=(smooth>threshold).astype(float)
    integ=uniform_filter1d(yes,size=max(1,int(.03*FS_PROC)))
    idx=np.flatnonzero(integ>.92)
    if len(idx)<int(.40*FS_PROC):raise ValueError("RF occupied interval too short")
    first=max(0,int(idx[0]-.015*FS_PROC));last=min(len(x)-1,int(idx[-1]+.015*FS_PROC))
    duration=(last-first)/FS_PROC
    if not LIMITS["min_pa_duration_s"]<duration<LIMITS["max_pa_duration_s"]:
        raise ValueError(f"RF interval implausible {duration:.3f}s")
    return dict(pa_rise_s=float(origin+first/FS_PROC),pa_fall_s=float(origin+last/FS_PROC),
        pa_duration_s=float(duration),noise_magnitude_p90=noise,carrier_magnitude_p96=peak,
        ratio_carrier_to_noise=peak/max(noise,1e-6),magnitude_threshold=threshold)

def _fit_pilot(envelope,t,pa_start):
    # Fast updates need denser timing samples; 12 kHz leaves 120 samples per
    # 100 Hz event and avoids a coarse pilot-clock alias.
    stride=4;ts=t[::stride];obs=envelope[::stride]
    win=max(3,int(round(.015*FS_PROC/stride)))
    best=None
    def linear_fit(x,y):
        var=float(np.var(x))
        if var<1e-9:return None
        slope=float(np.mean((x-x.mean())*(y-y.mean()))/var)
        intercept=float(y.mean()-slope*x.mean())
        fitted=intercept+slope*x
        error=float(np.sqrt(np.mean((y-fitted)**2))/max(float(np.ptp(y)),1e-9))
        corr=float(np.corrcoef(x,y)[0,1])
        return error,corr,slope,intercept
    def evaluate(period,offset):
        start=pa_start+offset
        lo=start-.012;hi=start+len(GAINS)*period+.012
        m=(ts>=lo)&(ts<=hi)
        if np.count_nonzero(m)<30:return None
        pred,_=_smooth_gain(GAINS,ts[m],start,period,win)
        return linear_fit(pred,obs[m])
    for period in np.arange(.009,.0110001,.0001):
        for offset in np.arange(-.020,.02501,.0005):
            r=evaluate(period,offset)
            if r is None or r[1]<.50:continue
            if best is None or r[0]<best["edge_error"]:
                best=dict(period_s=float(period),offset_from_pa_s=float(offset),
                          edge_error=r[0],correlation=r[1],gain_slope_hz_per_code=r[2],
                          disabled_intercept_hz=r[3])
    coarse=best
    if coarse is None:return None
    for period in np.arange(max(.009,coarse["period_s"]-.00015),
                            min(.011,coarse["period_s"]+.000151),.00001):
        for offset in np.arange(max(-.020,coarse["offset_from_pa_s"]-.001),
                                min(.025,coarse["offset_from_pa_s"]+.00101),.00005):
            r=evaluate(period,offset)
            if r is None or r[1]<.50:continue
            if r[0]<best["edge_error"]:
                best=dict(period_s=float(period),offset_from_pa_s=float(offset),
                          edge_error=r[0],correlation=r[1],gain_slope_hz_per_code=r[2],
                          disabled_intercept_hz=r[3])
    # Clock recovery uses the entire known gain code, like a known sync
    # sequence. Transfer gain/intercept and their reported pilot error remain
    # fit only on the first 16 pilot events.
    start=pa_start+best["offset_from_pa_s"]
    lo=start-.012;hi=start+len(PILOT)*best["period_s"]+.012
    m=(ts>=lo)&(ts<=hi)
    pred,_=_smooth_gain(PILOT,ts[m],start,best["period_s"],win)
    q=linear_fit(pred,obs[m])
    best["edge_error"],best["correlation"],best["gain_slope_hz_per_code"],best["disabled_intercept_hz"]=q
    return best

def analyze_f(f,mag,*,origin=FIRST_S):
    f=np.asarray(f,float);t=origin+np.arange(len(f))/FS_PROC
    pa=_detect_pa(mag,origin);env=_envelope(f,t)
    fit=_fit_pilot(env,t,pa["pa_rise_s"])
    if fit is None:raise ValueError("pilot timing fit failed")
    period=fit["period_s"];start=pa["pa_rise_s"]+fit["offset_from_pa_s"]
    win=max(3,int(round(.015*FS_PROC)))
    predicted_gain,_=_smooth_gain(GAINS,t,start,period,win)
    predicted=fit["disabled_intercept_hz"]+fit["gain_slope_hz_per_code"]*predicted_gain
    hold_start=start+len(PILOT)*period+.0075
    hold_end=start+len(GAINS)*period-.0075
    hm=(t>=hold_start)&(t<hold_end)
    residual=env[hm]-predicted[hm]
    scale=max(float(np.ptp(predicted[hm])),1e-9)
    nrmse=float(np.sqrt(np.mean(residual**2))/scale)
    maxerr=float(np.max(np.abs(residual))/scale)
    g60=fit["disabled_intercept_hz"]+fit["gain_slope_hz_per_code"]*60.
    zero=max(0.,fit["disabled_intercept_hz"])/max(g60,1e-9)
    q=dict(qualified=bool(
        LIMITS["accepted_event_period_s"][0]<=period<=LIMITS["accepted_event_period_s"][1]
        and LIMITS["min_pa_duration_s"]<=pa["pa_duration_s"]<=LIMITS["max_pa_duration_s"]
        and fit["correlation"]>=LIMITS["minimum_pilot_gain_correlation"]
        and fit["edge_error"]<=LIMITS["maximum_pilot_edge_fit_nrmse"]
        and fit["gain_slope_hz_per_code"]>0 and nrmse<=LIMITS["max_holdout_nrmse_fullscale"]
        and maxerr<=LIMITS["max_holdout_absolute_error_fullscale"]
        and zero<=LIMITS["max_zero_gain_leakage_fullscale"]),
        pilot_mapping_monotone=bool(fit["gain_slope_hz_per_code"]>0),
        gain60_deviation_hz=float(g60),zero_gain_leakage_fraction=float(zero),
        heldout_normalized_rmse=nrmse,heldout_max_abs_error_fullscale=maxerr,
        limits=LIMITS)
    return dict(study="TX-15G v6 fixed-tone REG70 100 Hz convolved-vector transfer",
        receiver_read_only=True,rf_pa_constant=True,reg40_unchanged=True,
        rf_amplitude_control_demonstrated=False,carrier=pa,pilot_fit=fit,
        qualification=q,caveat="REG70 shapes internally generated audio-tone FM deviation; it is not PA RF-envelope control.")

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
