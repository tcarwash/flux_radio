#!/usr/bin/env python3
"""Measure held-carrier stability and keyed timing from a raw RTL-SDR capture."""
import argparse
import json
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly, convolve, find_peaks

def analyze(raw, rate=1024000, center=433750000):
    z=(raw[::2].astype(np.float32)-127.5)+1j*(raw[1::2].astype(np.float32)-127.5)
    n=16384
    a=z[:len(z)//n*n].reshape(-1,n)
    f=np.fft.fftshift(np.fft.fftfreq(n,1/rate))
    ps=abs(np.fft.fftshift(np.fft.fft(a*np.hanning(n),axis=1),axes=1))**2
    base=np.median(ps[:int(.75*rate/n)],axis=0)
    key=np.max(ps[int(.75*rate/n):],axis=0)
    j=np.where(abs(f+250000)<75000)[0]
    idx=j[np.argmax((key/(base+1e-12))[j])]
    fc=f[idx]
    x=resample_poly(z*np.exp(-2j*np.pi*fc*np.arange(len(z))/rate),1,80)
    F=rate/80
    power=np.abs(x)**2
    smooth=convolve(power,np.ones(128)/128,mode='same')
    noise=np.median(smooth[:int(.5*F)])
    high=np.percentile(smooth,95)
    # 10 ms envelope smoothing bridges the observed 94 Hz PA dropouts.
    threshold=noise+.05*(high-noise)
    edge=np.diff(np.r_[False,smooth>threshold,False].astype(int))
    pulses=[(a,b) for a,b in zip(np.where(edge==1)[0],np.where(edge==-1)[0]) if b-a>F*.025]
    durs=[(b-a)/F*1000 for a,b in pulses]
    gaps=[(a-c)/F*1000 for (_,c),(a,_) in zip(pulses,pulses[1:])]
    dashes=[]
    for a,b in pulses:
        if (b-a)/F<.12:continue
        y=x[a+int(.015*F):b-int(.015*F)]
        t=np.arange(len(y))/F
        p=abs(y)**2
        env=convolve(p,np.ones(13)/13,mode='valid')
        ef=np.fft.rfftfreq(16384,1/F)
        ep=abs(np.fft.rfft((env-env.mean())*np.hanning(len(env)),16384))**2
        k=np.where((ef>=75)&(ef<=115))[0];k=k[np.argmax(ep[k])]
        nfft=16384
        ff=np.fft.fftshift(np.fft.fftfreq(nfft,1/F))
        sp=abs(np.fft.fftshift(np.fft.fft(y*np.hanning(len(y)),nfft)))**2
        peak=ff[np.argmax(sp)]
        # Adjacent 94.5 Hz sideband bin peak relative to carrier peak.
        sb=[]
        for sign in (-1,1):
            mask=abs(ff-(peak+sign*94.5))<8
            sb.append(float(10*np.log10(sp[mask].max()/sp.max())))
        dashes.append(dict(carrier_hz=float(center+fc+peak),
            envelope_10_90_db=float(10*np.log10(np.percentile(env,90)/max(1e-12,np.percentile(env,10)))),
            ripple_hz=float(ef[k]),ripple_power_fraction=float(2*np.sqrt(ep[k])/(np.hanning(len(env)).sum()*env.mean())),
            sidebands_94hz_dbc=sb))
    return dict(carrier_peak_over_baseline_db=float(10*np.log10(key[idx]/base[idx])),
        envelope_snr_db=float(10*np.log10(max(1e-12,high-noise)/max(1e-12,noise))),
        adc_endpoint_samples=int(np.count_nonzero((raw==0)|(raw==255))),
        pulse_count=len(pulses),pulse_lengths_ms=durs,gaps_ms=gaps,dashes=dashes)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('capture',type=Path)
    a=p.parse_args()
    out=analyze(np.load(a.capture))
    a.capture.with_suffix('.analysis.json').write_text(json.dumps(out,indent=2))
    print('Elements:',out['pulse_count'],'peak SNR:',round(out['carrier_peak_over_baseline_db'],1),'dB; clipped:',out['adc_endpoint_samples'])
    print('Durations ms:',np.round(out['pulse_lengths_ms'],1))
    print('Gaps ms:',np.round(out['gaps_ms'],1))
    for d in out['dashes']: print(d)
if __name__=='__main__':main()
