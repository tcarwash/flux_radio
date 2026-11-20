#!/usr/bin/env python3
"""Analyze time-domain CW edges and integrated keyed spectrum of a stable capture."""
import argparse,json
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly,convolve

def analyze(raw,rate=1024000,center=433750000):
    z=(raw[::2].astype('f')-127.5)+1j*(raw[1::2].astype('f')-127.5)
    n=16384; f=np.fft.fftshift(np.fft.fftfreq(n,1/rate))
    a=z[:len(z)//n*n].reshape(-1,n)
    spec=np.abs(np.fft.fftshift(np.fft.fft(a*np.hanning(n),axis=1),axes=1))**2
    base=np.median(spec[:int(.75*rate/n)],axis=0)
    j=np.where(abs(f+250000)<75000)[0]
    k=j[np.argmax(np.max(spec[int(.75*rate/n):,j],axis=0)/(base[j]+1e-12))]
    x=resample_poly(z*np.exp(-2j*np.pi*f[k]*np.arange(len(z))/rate),1,20)
    F=rate/20; p=convolve(abs(x)**2,np.ones(26)/26,mode='same')
    lo=np.median(p[:int(.5*F)]); hi=np.percentile(p,95)
    v=np.sqrt(np.maximum(0,p-lo)/max(1e-12,hi-lo))
    e=np.diff(np.r_[False,v>2**-.5,False].astype(int))
    pulses=[(a,b) for a,b in zip(np.where(e==1)[0],np.where(e==-1)[0]) if b-a>F*.025]
    if len(pulses)!=16:raise ValueError(f'Expected 16 stable AG7SU elements, found {len(pulses)}')
    r=[]; q=[]; shape=[]
    # Rise/fall times use 10% and 90% voltage amplitude, not 10%/90% power.
    for a,b in pulses:
        rad=int(.025*F)
        rising=v[a-rad:a+rad]; falling=v[b-rad:b+rad]
        i10=np.where(rising>=.1)[0]; i90=np.where(rising>=.9)[0]
        j90=np.where(falling>=.9)[0]; j10=np.where(falling<=.1)[0]
        if len(i10) and len(i90):r.append(float((i90[0]-i10[0])/F*1000))
        if len(j90) and len(j10):
            after=j10[j10>j90[-1]]
            if len(after):q.append(float((after[0]-j90[-1])/F*1000))
        shape.append(dict(dur_ms=float((b-a)/F*1000),
            rise=[round(float(v[a+round(ms*F/1000)]),3) for ms in [-3,-2,-1,-.5,0,.5,1,2,3,5,8]],
            fall=[round(float(v[b+round(ms*F/1000)]),3) for ms in [-3,-2,-1,-.5,0,.5,1,2,3,5,8]]))
    # Integrated excess energy in carrier-relative bands; identical processing for A/B.
    # Remove frequency drift with a single linear phase fit to the longest dash.
    a,b=max(pulses,key=lambda x:x[1]-x[0]); y=x[a+int(.02*F):b-int(.02*F)]
    slope=np.polyfit(np.arange(len(y)),np.unwrap(np.angle(y)),1)[0]
    ys=x[int(pulses[0][0]-.04*F):int(pulses[-1][1]+.04*F)]
    ys=ys*np.exp(-1j*slope*np.arange(len(ys)))
    ff=np.fft.fftshift(np.fft.fftfreq(len(ys),1/F)); sp=abs(np.fft.fftshift(np.fft.fft(ys)))**2
    den=sp[abs(ff)<250].sum()
    bands={f'{a}-{b}Hz':float(10*np.log10(sp[(abs(ff)>=a)&(abs(ff)<b)].sum()/den)) for a,b in [(250,500),(500,1000),(1000,2000),(2000,5000)]}
    # Compare held-dash audio tone sidebands, excluding keying transients.
    tones=[700,1400,2100,2800]
    sidebands=[]
    for a,b in pulses:
        if (b-a)/F<.12:continue
        y=x[a+int(.025*F):b-int(.025*F)]
        t=np.arange(len(y))/F
        fit=np.polyfit(t,np.unwrap(np.angle(y)),2)
        y=y*np.exp(-1j*np.polyval(fit,t))
        nfft=65536
        f2=np.fft.fftshift(np.fft.fftfreq(nfft,1/F))
        s2=abs(np.fft.fftshift(np.fft.fft(y*np.hanning(len(y)),nfft)))**2
        main=s2[abs(f2)<50].sum()
        sidebands.append([float(10*np.log10(max(s2[abs(f2-h)<35].sum(),s2[abs(f2+h)<35].sum())/main)) for h in tones])
    tone_median=dict(zip(map(str,tones),np.median(sidebands,axis=0).tolist()))
    tone_worst=dict(zip(map(str,tones),np.max(sidebands,axis=0).tolist()))
    return dict(tone_sideband_median_dbc=tone_median,tone_sideband_worst_dbc=tone_worst,count=len(pulses),rise_ms=r,fall_ms=q,median_rise_ms=float(np.median(r)),median_fall_ms=float(np.median(q)),edge_samples=shape,dot_ms=[d['dur_ms'] for d in shape if d['dur_ms']<100],dash_ms=[d['dur_ms'] for d in shape if d['dur_ms']>=100],gaps_ms=[float((a-c)/F*1000) for (_,c),(a,_) in zip(pulses,pulses[1:])],spectral_bands_dbc=bands)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('capture',type=Path);a=p.parse_args()
    result=analyze(np.load(a.capture));a.capture.with_suffix('.edges.json').write_text(json.dumps(result,indent=2))
    print({k:v for k,v in result.items() if k!='edge_samples'})
