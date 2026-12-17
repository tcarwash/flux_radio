#!/usr/bin/env python3
"""Fit bounded two-state AM smoothing to physical K6B 500Hz polar RF envelope.

Uses the existing 200us lead 0x12/0x0A IQ. Gain-code state is an ideal
50%-duty 500Hz square sequence. Warmup enforces periodic steady-state.
This identifies an EFFECTIVE envelope response, not a unique chip transfer
function or independent GPIO/REG36 write latency.
"""
import argparse,json
from pathlib import Path
import numpy as np
from scipy.optimize import least_squares
from scipy.signal import resample_poly
from scipy.ndimage import gaussian_filter1d

FS=1024000
RATE=32000
PERIOD=0.002
GAIN_LOW_RATIO=10**((-11.3970446138+3.4346924810)/20)
PHASE_SMOOTH=0.018

def response(phase_ms,tau_down_ms,tau_up_ms,low_ratio=GAIN_LOW_RATIO,
             duration=0.080,rate=RATE):
    """Single 500Hz high/low code waveform, low code is attenuated.
    Phase of the discrete 500Hz control input is relative to arbitrary
    physical IQ capture window start; not independently a hardware delay.
    """
    dt=1/rate
    n=round(duration*rate)
    warmup=round(.016*rate)
    t=np.arange(-warmup,n,dtype=float)/rate
    phase=2*np.pi*(t-phase_ms*.001)/PERIOD
    v=np.sin(phase)
    # Rounded sign avoids hard discontinuities in phase optimization.
    hi=.5*(1+v/np.sqrt(v*v+PHASE_SMOOTH**2))
    target=low_ratio+(1-low_ratio)*hi
    out=np.empty(len(t),float)
    state=.5*(1+low_ratio)
    a_down=1-np.exp(-dt/(tau_down_ms*.001))
    a_up=1-np.exp(-dt/(tau_up_ms*.001))
    for j,value in enumerate(target):
        a=a_down if value<state else a_up
        state+=a*(value-state)
        out[j]=state
    return out[warmup:]

def fit_envelope(obs,low_ratio=GAIN_LOW_RATIO,rate=RATE,fit_ratio=False):
    raw=np.asarray(obs,float)
    if len(raw)<rate*.06:raise ValueError('at least 60ms of steady IQ envelope required')
    raw=gaussian_filter1d(raw,1.5)
    raw/=raw.mean()
    tlen=len(raw)/rate
    # Phase has 2ms periodic ambiguity. Explore local minima.
    opt=None
    for seed in (0,.4,.8,1.2,1.6):
        def fun(p):
            ratio=p[3] if fit_ratio else low_ratio
            m=response(p[0],p[1],p[2],ratio,tlen,rate)
            m=m/m.mean()
            return m-raw
        x0=[seed,.7,.5]+([low_ratio] if fit_ratio else [])
        bounds=([0,.10,.10]+([.20] if fit_ratio else []),
                [1.999,3.5,3.5]+([.85] if fit_ratio else []))
        sol=least_squares(fun,x0,bounds=bounds,max_nfev=95,ftol=1e-7,xtol=1e-7)
        err=float(np.sqrt(np.mean(sol.fun**2)))
        if opt is None or err<opt[0]:
            opt=(err,sol.x,sol)
    err,params,_=opt
    m=response(*params[:3],low_ratio=params[3] if fit_ratio else low_ratio,
               duration=tlen,rate=rate)
    norm=m/m.mean()
    def fft_component(x,hz):
        t=np.arange(len(x))/rate
        return float(2*abs(np.mean((x-x.mean())*np.exp(-2j*np.pi*hz*t))))
    return {'relative_rms_error':err,
            'fit_phase_offset_ms_relative_capture_start':float(params[0]),
            'tau_reduction_ms':float(params[1]),
            'tau_increase_ms':float(params[2]),
            'gain_low_to_high_static_ratio_assumed':float(low_ratio),
            'gain_low_to_high_ratio_fit':float(params[3]) if fit_ratio else None,
            'observed_fundamental500_norm':fft_component(raw,500),
            'modeled_fundamental500_norm':fft_component(norm,500),
            'observed_harmonic1500_norm':fft_component(raw,1500),
            'modeled_harmonic1500_norm':fft_component(norm,1500),
            'observed_harmonic2500_norm':fft_component(raw,2500),
            'modeled_harmonic2500_norm':fft_component(norm,2500),
            'rms_normalized_envelope':float(np.std(raw)),
            'rms_normalized_modeled_envelope':float(np.std(norm)),
            'model_kind':'bounded asymmetric first-order smoothing of measured code 0x12/0x0A at 500Hz',
            'limitations':['Observed waveform may contain FSK AM-PM and amplitude ripple not modeled',
                           'Phase parameter is relative to arbitrary IQ sample index, not register-write hardware latency',
                           'Response is effective small-period periodic response, not one unique device parameter set',
                           'Calibration low/high voltage ratio from different SDR capture',
                           '10+ periods of warmup before evaluation']}

def analyze(iq,window=(.716,.796),fit_ratio=False):
    z=np.asarray(iq,np.complex64)
    y=resample_poly(z*np.exp(2j*np.pi*281200*np.arange(len(z))/FS),1,FS//RATE)
    a,b=window
    x=abs(y[round(a*RATE):round(b*RATE)])
    v=fit_envelope(x,fit_ratio=fit_ratio)
    v['window_s']=[a,b]
    return v

def main():
    p=argparse.ArgumentParser()
    p.add_argument('iq',type=Path);p.add_argument('--window',type=float,nargs=2,default=[.716,.796])
    p.add_argument('--fit-ratio',action='store_true');p.add_argument('--out',type=Path)
    args=p.parse_args()
    iq=np.fromfile(args.iq,np.complex64)
    record=analyze(iq,args.window,args.fit_ratio)
    txt=json.dumps(record,indent=2)+'\n'
    if args.out:args.out.write_text(txt)
    else:print(txt)
if __name__=='__main__':main()
