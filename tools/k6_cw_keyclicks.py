#!/usr/bin/env python3
"""Offline, receive-side CW key-click comparison from immutable RTL-SDR IQ.

Reports keyed-pulse near-carrier spectral *ratios* versus a same-length idle
baseline, plus idealized square/raised-cosine references. NOT an RF spectrum
mask, a measured PA transfer function, conducted power, or FCC acceptance.
No SDR/radio access; SHA256 of raw bytes must match capture metadata.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly, butter, sosfiltfilt


def _spectrum(z: np.ndarray) -> np.ndarray:
    w=np.hanning(len(z))
    return abs(np.fft.fft(z*w))**2


def _bands(spectrum: np.ndarray, fs: float) -> dict:
    freq=np.fft.fftfreq(len(spectrum),1/fs)
    bands=[('carrier',0,200),('near',200,1000),('mid',1000,5000),
           ('wide',5000,20000)]
    return {name:float(np.sum(spectrum[(abs(freq)>=lo)&(abs(freq)<hi)]))
            for name,lo,hi in bands}


def _ratio(s: dict)->dict:
    main=s['carrier']
    return {name:round(float(10*np.log10(max(s[name],1e-20)/max(main,1e-20))),2)
            for name in ('near','mid','wide')}


def _ideal(rate: int, length: int, marks: list, ramp_ms: float):
    z=np.zeros(length,dtype=np.float64)
    ramp=int(round(rate*ramp_ms/1000))
    for start,end in marks:
        i=max(0,int(round(rate*start)))
        j=min(length,int(round(rate*end)))
        if i>=j:continue
        y=np.ones(j-i,dtype=np.float64)
        rr=min(ramp,(j-i)//2)
        if rr:
            phase=np.arange(rr,dtype=np.float64)/rr
            y[:rr]=np.sin(.5*np.pi*phase)**2
            y[-rr:]=np.cos(.5*np.pi*phase)**2
        z[i:j]=y
    return z


def analyze(iq_npy: Path, meta_json: Path, run_json: Path) -> dict:
    meta=json.loads(meta_json.read_text())
    run=json.loads(run_json.read_text())
    fs=int(meta['sample_rate_hz'])
    if fs!=1024000 or not run['tx_success']:
        raise ValueError('requires a successful 1.024 MSPS physical witness run')
    if run['result']['result']!=8 or run['result']['returned'] is not True:
        raise ValueError('expected terminal ACK for two-dot EE CW module')
    if not (meta['sample_rate_hz']==fs
            and meta['capture_center_hz']==446250000
            and meta['manual_gain_tenth_db']==0):
        raise ValueError('wrong SDR center or gain')
    raw=np.load(iq_npy,mmap_mode='r',allow_pickle=False)
    if raw.dtype!=np.uint8 or raw.ndim!=1 or len(raw)%2:
        raise ValueError('unexpected raw IQ layout')
    digest=hashlib.sha256(raw.tobytes()).hexdigest()
    if digest!=meta['iq_raw_u8_sha256']:
        raise ValueError('IQ SHA256 mismatch')
    start=float(run['rx_start_epoch'])
    command=float(run['module_start_epoch'])
    samples=len(raw)//2
    if not start+4.0<command<start+samples/fs-1.25:
        raise ValueError('insufficient IQ before/after CW keying')
    # Exact same 710-ms analysis windows for keyed and idle traces.
    onset=.49
    duration=.71
    def extract(relative_start):
        i=int(round((command+relative_start-start)*fs))
        j=i+int(duration*fs)
        if i<0 or j>samples:raise ValueError('IQ window out of range')
        b=raw[2*i:2*j]
        return (b[::2].astype(np.float32)-127.5) + 1j*(b[1::2].astype(np.float32)-127.5)
    key=extract(onset)
    idle=extract(-2.50)
    # Estimate the RF carrier frequency using the first dot plateau,
    # whose CWI RF is already known to be near 446MHz, not near the SDR LO.
    i=int((.716-onset)*fs)
    short=key[i:i+int(.048*fs)]
    nfft=2**18
    sp=abs(np.fft.fft(short*np.hanning(len(short)),nfft))**2
    frequency=np.fft.fftfreq(nfft,1/fs)
    scan=(frequency>-330000)&(frequency<-200000)
    index=np.flatnonzero(scan)[np.argmax(sp[scan])]
    hz=float(frequency[index])
    if abs(hz+250000)>60000:
        raise ValueError('carrier outside bounded CW search')
    factor=8
    rate=fs//factor
    ph=np.exp(-2j*np.pi*hz*np.arange(len(key))/fs)
    keyed=resample_poly(key*ph,1,factor)
    idle_bb=resample_poly(idle*ph,1,factor)
    # The RX amplitude filter is for pulse detection only, not spectral
    # measurements; the FFT uses unfiltered complex IQ after decimation.
    env=np.abs(sosfiltfilt(butter(4,1800,fs=rate,output='sos'),keyed))
    off=np.median(np.abs(idle_bb))
    carrier=np.percentile(env,99)
    if carrier<off*4:
        raise ValueError('insufficient keyed carrier power above noise')
    threshold=off+0.27*(carrier-off)
    detect=env>threshold
    intervals=[]
    on=False
    for k,is_on in enumerate(detect):
        if is_on and not on:
            initial=k
            on=True
        if on and (not is_on or k==len(detect)-1):
            end=k if not is_on else k+1
            if end-initial>=int(.025*rate):
                intervals.append([initial/rate,end/rate])
            on=False
    if len(intervals)!=2:
        raise ValueError(f'expected two valid CW pulses, observed {len(intervals)}')
    if not(.13<intervals[1][0]-intervals[0][0]<.35):
        raise ValueError('invalid CW dot spacing')
    if any(not(.035<=e-s<=.10) for s,e in intervals):
        raise ValueError('invalid keyed pulse length')
    sig=_bands(_spectrum(keyed),rate)
    floor=_bands(_spectrum(idle_bb),rate)
    corrected={n:max(sig[n]-floor[n],0) for n in sig}
    reference={}
    for ramp in (0,2,5,10):
        model=_ideal(rate,len(keyed),intervals,ramp)
        reference[str(ramp)+'ms']=_ratio(_bands(_spectrum(model),rate))
    floor_relative={n:round(10*np.log10(max(sig[n],1e-20)/max(floor[n],1e-20)),2)
        for n in sig}
    # If an observed offband is within 3 dB of idle noise, it is not
    # informative about the transmitter's sideband power.
    resolved={n:bool(floor_relative[n]>=3) for n in ('near','mid','wide')}
    raw_ratio=_ratio(sig)
    result=dict(kind='raw receive-side near-carrier CW comparison',
      source='physical SDR IQ; no conducted calibration',
      observed_carrier_hz=round(meta['capture_center_hz']+hz,2),
      gain_tenth_db=meta['manual_gain_tenth_db'],
      sample_rate_hz=fs,
      analysis_span_s=duration,
      detected_dot_intervals_rel_to_command=[
        [round(onset+s,5),round(onset+e,5)] for s,e in intervals],
      spectral_band_definition_hz={
        'carrier':'|offset| <200',
        'near':'200 <= |offset| <1000',
        'mid':'1000 <= |offset| <5000',
        'wide':'5000 <= |offset| <20000'},
      receiver_total_band_ratio_to_carrier_db=raw_ratio,
      keyed_band_above_idle_db=floor_relative,
      offband_resolved_above_idle_3db=resolved,
      noise_corrected_band_ratio_db={n:(_ratio(corrected)[n] if resolved[n] else None) for n in ('near','mid','wide')},
      ideal_matched_dot_reference_ratios_db=reference,
      tx_certification=False,receiver_only=True,
      pa_envelope_measured_independently=False,
      raw_iq_sha256=digest)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--iq-npy',type=Path,required=True)
    p.add_argument('--meta-json',type=Path,required=True)
    p.add_argument('--run-json',type=Path,required=True)
    p.add_argument('--out',type=Path)
    a=p.parse_args()
    r=analyze(a.iq_npy,a.meta_json,a.run_json)
    if a.out:
        with a.out.open('x') as f:json.dump(r,f,indent=2);f.write('\n')
    print(json.dumps(r,indent=2))


if __name__=='__main__':main()
