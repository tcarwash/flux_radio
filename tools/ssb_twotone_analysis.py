#!/usr/bin/env python3
"""Relative two-tone spectrum and phase-only / ideal-envelope comparison."""
import argparse,json
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly
from ssb_k6_twotone_seq import generate,RATE,N,DIAL,F1,F2,RATIO,mf

def spectrum(q, rate):
    q=np.asarray(q); nfft=65536
    if len(q)<128 or len(q)>nfft:raise ValueError('invalid analysis window')
    f=np.fft.fftfreq(nfft,1/rate)
    p=abs(np.fft.fft(q*np.hanning(len(q)),nfft))**2
    def peak(hz):
        idx=np.flatnonzero(abs(f-hz)<35)
        j=idx[np.argmax(p[idx])]
        return float(f[j]),float(p[j])
    main=peak(F1)[1]
    if main<=0:raise ValueError('no reference tone')
    rows={}
    for hz in (F1,F2,2*F1-F2,2*F2-F1,3*F1-2*F2,3*F2-2*F1):
        freq,power=peak(hz);rows[str(hz)]={'peak_hz':freq,'dbc':float(10*np.log10(max(power,1e-30)/main))}
    usb=p[(f>=300)&(f<=2700)].sum();lsb=p[(f<=-300)&(f>=-2700)].sum()
    return {'tones':rows,'usb_lsb_db':float(10*np.log10(usb/max(lsb,1e-30)))}

def compare(cal):
    seq,meta=generate(cal);g,h=mf.gain_table(cal)
    rate=32000;up=rate//RATE
    hz=np.interp(seq,g,h)-DIAL
    t=np.arange(N*up)/rate
    z=np.exp(2j*np.pi*np.r_[0,np.cumsum(np.repeat(hz,up)[:-1])]/rate)
    ideal=np.exp(2j*np.pi*F1*t)+RATIO*np.exp(2j*np.pi*F2*t)
    env=abs(ideal)
    # Illustrative only: assumes instantaneous, independent linear RF amplitude.
    return {'sequence':meta,'phase_only':spectrum(z,rate),
            'ideal_envelope_with_quantized_phase':spectrum(z*env,rate),
            'ideal_linear_ssb':spectrum(ideal,rate),
            'envelope_peak_to_trough_db':float(20*np.log10(env.max()/env.min()))}

def analyze(z,fs,coarse,ref_window,signal_window):
    rate=32000
    if fs%rate:raise ValueError('sample rate must be integer multiple of 32 kHz')
    y=resample_poly(z*np.exp(-2j*np.pi*coarse*np.arange(len(z))/fs),1,fs//rate)
    def cut(w):
        a,b=w
        if not 0<=a<b<=len(y)/rate:raise ValueError('bad analysis window')
        return y[round(a*rate):round(b*rate)]
    r=cut(ref_window)
    ref=np.polyfit(np.arange(len(r))/rate,np.unwrap(np.angle(r)),1)[0]/(2*np.pi)
    q=cut(signal_window);q=q*np.exp(-2j*np.pi*(ref+DIAL)*np.arange(len(q))/rate)
    return {'native_reference_baseband_hz':float(coarse+ref),'reference_window_s':ref_window,
            'signal_window_s':signal_window,'dial_hz':DIAL,'measured':spectrum(q,rate)}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('cal',type=Path)
    p.add_argument('--iq',type=Path);p.add_argument('--coarse-hz',type=float,default=-281237.88)
    p.add_argument('--ref',nargs=2,type=float);p.add_argument('--signal',nargs=2,type=float)
    a=p.parse_args();d=compare(json.loads(a.cal.read_text()))
    if a.iq:d.update(analyze(np.fromfile(a.iq,np.complex64),1024000,a.coarse_hz,a.ref,a.signal))
    print(json.dumps(d,indent=2))
if __name__=='__main__':main()
