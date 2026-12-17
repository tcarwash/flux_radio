#!/usr/bin/env python3
"""Post-hoc K6B 0x22 -> 0x21 -> 0x22 complex RF pulse analysis.

Uses 1ms IQ bins, fits an amplitude step with a sloped baseline, then
fits residual phase against a quadratic drift. The transition times are
INFERRED from IQ, never GPIO or RFIC edge measurements. Do not treat as
absolute output power or certify gain monotonicity.
"""
import argparse,json
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly

FS=1024000
RATE=32000

def downconvert(raw):
    raw=np.asarray(raw,np.complex64)
    t=np.arange(len(raw),dtype=float)/FS
    return resample_poly(raw*np.exp(2j*np.pi*281200*t),1,FS//RATE)

def bin_signal(y,seconds_low=.690,seconds_high=.790):
    a,b=round(seconds_low*RATE),round(seconds_high*RATE)
    q=np.asarray(y)[a:b]
    count=len(q)//32
    bins=q[:count*32].reshape(count,32)
    time=seconds_low+(np.arange(count)+.5)*.001
    sig=np.mean(bins,axis=1)
    amp=20*np.log10(np.maximum(abs(sig),1e-12))
    phi=np.unwrap(np.angle(sig))
    return time,amp,phi

def estimate_binned(time,amp,phi,edge_range=(.715,.752),width_range=(.021,.034)):
    if len(time)<60:raise ValueError('too little carrier for three plateaus')
    mid=(time[0]+time[-1])/2
    x=np.asarray(time)-mid
    best=None
    # 1 ms edge grid, guard 2ms around transitions against settle/SDR FIR
    for edge in np.arange(edge_range[0],edge_range[1]+.0001,.001):
        for width in np.arange(width_range[0],width_range[1]+.0001,.001):
            finish=edge+width
            if not (time[5]<edge<finish<time[-6]):continue
            quiet=(abs(time-edge)>.002)&(abs(time-finish)>.002)
            inside=(time>edge)&(time<finish)
            q=quiet & np.isfinite(amp)
            indicator=inside.astype(float)
            X=np.column_stack((np.ones(q.sum()),x[q],indicator[q]))
            coef=np.linalg.lstsq(X,amp[q],rcond=None)[0]
            err=amp[q]-X@coef
            # Prefers clear two-edge fit, not a single sample or flat noise.
            sse=float(np.sum(err**2))
            if best is None or sse<best[0]:
                best=(sse,float(edge),float(finish),coef,err,q,indicator)
    if best is None:raise ValueError('no plausible on/off edges')
    sse,start,end,c,err,q,indicator=best
    X=np.column_stack((np.ones(q.sum()),x[q],indicator[q]))
    cov=np.linalg.inv(X.T@X)*sse/(len(err)-3)
    amp_se=float(np.sqrt(max(0,cov[2,2])))
    # Fit physical complex carrier phase outside pulse, allowing LO drift.
    outer=q&(indicator==0)
    P=np.column_stack((np.ones(outer.sum()),x[outer],x[outer]**2))
    phase_fit=np.linalg.lstsq(P,phi[outer],rcond=None)[0]
    pi=np.column_stack((np.ones(sum(q& (indicator==1))),x[q&(indicator==1)],x[q&(indicator==1)]**2))
    phase_diff=phi[q&(indicator==1)]-pi@phase_fit
    phase_deg=float(np.degrees(np.mean(phase_diff)))
    phase_scatter=float(np.degrees(np.std(phase_diff)))
    # Amplitude residual difference also report fixed, independent
    # windows; protect against an overconfident searched edge solution.
    def mean_db(a,b):
        s=(time>=a)&(time<b)
        return float(amp[s].mean())
    fixed={'before_0x22_dbfs':mean_db(start-.015,start-.005),
           'during_0x21_dbfs':mean_db(start+.007,end-.006),
           'after_0x22_dbfs':mean_db(end+.005,end+.015)}
    fixed['relative_db']=fixed['during_0x21_dbfs']-(
        fixed['before_0x22_dbfs']+fixed['after_0x22_dbfs'])/2
    return {
        'gain_code_reference':'0x22','gain_code_candidate':'0x21',
        'fit_first_edge_s':start,'fit_second_edge_s':end,
        'measured_middle_plateau_s':end-start,
        'relative_amplitude_db':float(c[2]),'amplitude_fit_standard_error_db':amp_se,
        'phase_shift_deg':phase_deg,'phase_within_pulse_scatter_deg':phase_scatter,
        'amplitude_fit_rms_db':float(np.sqrt(np.mean(err**2))),
        'fixed_guarded_windows':fixed,
        'calibrated_absolute_rf_power':False,
        'note':'One pulse only; edge times posthoc fitted from SDR amplitude, not physical REG36 writes. '
               'Uncertainty is regression scatter conditional on searched edges, not full system accuracy.'}

def analyze_iq(raw):
    y=downconvert(raw)
    return estimate_binned(*bin_signal(y))

def main():
    p=argparse.ArgumentParser()
    p.add_argument('iq',type=Path)
    p.add_argument('--result',type=Path)
    a=p.parse_args()
    if a.result:
        r=json.loads(a.result.read_text())
        assert r['original_restored'] and r['runs']['calibration']['module_result']['result']==89
        assert r['runs']['calibration']['cleanup_verified']
    z=np.fromfile(a.iq,np.complex64)
    print(json.dumps(analyze_iq(z),indent=2))

if __name__=='__main__':main()
