#!/usr/bin/env python3
"""Identify the 2ksps REG70 phase grid in physical K6B polar IQ.
Read-only SDR analysis: no radio access. This is a lag/slope hypothesis, not
proof of absolute instantaneous tuning or PA phase transfer.
"""
import argparse,json,re
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly
from scipy.ndimage import gaussian_filter1d
from ssb_k6_twotone_seq import DIAL,RATE,N,mf

FS=1024000
RATE_IQ=32000

def sequence(header):
    txt=Path(header).read_text()
    data=txt.split('ss_seq[SS_N]={',1)[1].split('};',1)[0]
    return np.array([int(v) for v in re.findall(r'\b\d+\b',data)],dtype=np.int64)

def identify(iq,cal,seq,low=.700,high=.722):
    if len(seq)!=N:raise ValueError('sequence must be 200 slots')
    raw=np.asarray(iq,dtype=np.complex64)
    y=resample_poly(raw*np.exp(2j*np.pi*281200*np.arange(len(raw))/FS),1,FS//RATE_IQ)
    # SNR-gated, smoothed complex phase differences: no abs-phase unwrap
    phase_delta=np.angle(y[1:]*y[:-1].conj())
    inst=np.r_[phase_delta[0],phase_delta]*RATE_IQ/(2*np.pi)
    inst=gaussian_filter1d(inst,sigma=2.3,mode='nearest')
    gt,ht=mf.gain_table(cal)
    coded=np.interp(seq,gt,ht)
    desired=np.repeat(coded,RATE_IQ//RATE)
    start=int(low*RATE_IQ);stop=int(high*RATE_IQ)
    arr=[]
    # step candidate offset with 1/32,000s precision, allowing unknown carrier
    for start_index in range(start,stop+1):
        obs=inst[start_index:start_index+len(desired)]
        if len(obs)!=len(desired):break
        x=desired-desired.mean()
        v=obs-obs.mean()
        denominator=np.linalg.norm(x)*np.linalg.norm(v)
        if denominator==0:continue
        corr=float(np.dot(x,v)/denominator)
        fit=float(np.dot(x,v)/np.dot(x,x))
        # robust high fit because B-chip phase changes must have correct sign
        arr.append((corr,start_index/RATE_IQ,fit,float(obs.mean())))
    arr.sort(reverse=True)
    return arr[:10],inst,y

def per_code(inst,offset,cal,seq,iq):
    gt,ht=mf.gain_table(cal)
    base=round(offset*RATE_IQ)
    nup=RATE_IQ//RATE
    vals={}
    for code in sorted(set(seq)):
        v=[]
        for i,x in enumerate(seq):
            if x!=code:continue
            chunk=inst[base+i*nup+5:base+(i+1)*nup-2]
            if len(chunk)>0:v.append(float(np.median(chunk)))
        vals[str(code)]={'observations':len(v),'observed_frequency_mean_hz':float(np.mean(v)),
                         'observed_frequency_std_hz':float(np.std(v)),
                         'calibrated_relative_hz':float(np.interp(code,gt,ht))}
    return vals

def main():
    p=argparse.ArgumentParser()
    p.add_argument('iq',type=Path)
    p.add_argument('cal',type=Path)
    p.add_argument('--seq',type=Path,default=Path('c/k6/mod/ssb_k6_twotone_seq.h'))
    p.add_argument('--lo',type=float,default=.700);p.add_argument('--hi',type=float,default=.722)
    args=p.parse_args()
    iq=np.fromfile(args.iq,np.complex64)
    cal=json.loads(args.cal.read_text());seq=sequence(args.seq)
    arr,inst,y=identify(iq,cal,seq,args.lo,args.hi)
    best=arr[0];print(json.dumps({'best_corr':best[0],'grid_start_s':best[1],'freq_scale':best[2],
              'freq_offset_mean_hz':best[3],'alternatives':arr,
              'per_code':per_code(inst,best[1],cal,seq,iq)},indent=2))
if __name__=='__main__':main()
