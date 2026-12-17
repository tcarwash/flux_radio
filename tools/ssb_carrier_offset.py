#!/usr/bin/env python3
"""Relative carrier reference from recorded CF32 IQ; never controls hardware.
The radio is assumed nominal. This is not traceable absolute calibration.
"""
import argparse,json
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly

def estimate(z,fs,lo,nominal,off_seconds=.2,search_hz=150000):
    z=np.asarray(z);n=8192
    if z.ndim!=1 or not np.isfinite(z).all() or fs<=0 or len(z)<n*40:raise ValueError('invalid IQ')
    a=abs(np.fft.fft(z[:len(z)//n*n].reshape(-1,n)*np.hanning(n),axis=1))**2
    f=np.fft.fftfreq(n,1/fs); k=int(off_seconds*fs/n)
    if k<5 or len(a)<k+8:raise ValueError('insufficient quiet baseline')
    floor=np.median(a[:k],axis=0)+1e-15
    ratio=10*np.log10((a+1e-15)/floor)
    mask=np.flatnonzero(abs(f-(nominal-lo))<search_hz)
    if not len(mask):raise ValueError('nominal outside capture')
    # Select persistent rather than one-frame high contrast, and require quiet before and after.
    best=None
    for j in mask:
        good=ratio[k:,j]>25
        edges=np.flatnonzero(np.diff(np.r_[False,good,False]));
        for l,r in zip(edges[::2],edges[1::2]):
            if r-l<5 or r==len(good):continue
            score=(r-l)*float(np.median(ratio[k+l:k+r,j]));
            if best is None or score>best[0]:best=(score,j,k+l,k+r)
    if best is None:raise ValueError('no persistent switched carrier')
    _,j,l,r=best;start=(l+1)*n;end=(r-1)*n
    if end-start<n*3:raise ValueError('short carrier plateau')
    y=z[start:end]*np.exp(-2j*np.pi*f[j]*np.arange(start,end)/fs)
    # 1.024 MS/s -> 16 ks/s when supported; arbitrary integer reduction otherwise.
    dec=max(1,int(fs/16000));y=resample_poly(y,1,dec);rate=fs/dec
    step=max(16,int(.008*rate));vals=[]
    for i in range(step,len(y)-2*step,step):
        q=y[i:i+step];phase=np.unwrap(np.angle(q));t=np.arange(len(q))/rate
        vals.append(float(f[j]+np.polyfit(t,phase,1)[0]/(2*np.pi)))
    if len(vals)<3:raise ValueError('insufficient phase windows')
    center=float(np.median(vals));spread=float(np.percentile(vals,95)-np.percentile(vals,5))
    return {'nominal_hz':nominal,'lo_hz':lo,'measured_baseband_hz':center,'apparent_carrier_hz':lo+center,'offset_hz':lo+center-nominal,'iq_correction_hz':nominal-lo-center,'plateau_seconds':[start/fs,end/fs],'contrast_db':float(np.median(ratio[l:r,j])),'frequency_p95_p5_hz':spread,'window_count':len(vals),'assumption':'transmitter nominal; relative not absolute calibration'}

def correct(z,fs,offset_hz):
    return np.asarray(z)*np.exp(-2j*np.pi*offset_hz*np.arange(len(z))/fs)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('iq',type=Path);p.add_argument('--fs',type=float,required=True);p.add_argument('--lo',type=float,required=True);p.add_argument('--nominal',type=float,required=True);p.add_argument('--out',type=Path);a=p.parse_args()
    z=np.fromfile(a.iq,np.complex64);d=estimate(z,a.fs,a.lo,a.nominal);print(json.dumps(d,indent=2));
    if a.out:
        with a.out.open('xb') as f:correct(z,a.fs,d['offset_hz']).astype(np.complex64).tofile(f)
if __name__=='__main__':main()
