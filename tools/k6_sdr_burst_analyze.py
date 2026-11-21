#!/usr/bin/env python3
"""Offline RTL-SDR RF-burst spectrogram/occupied-bandwidth check (no radio I/O).

Used for a single short Flux FM PTT smoke test. Absolute RF power,
frequency accuracy, emission masks, and calibrated deviation are NOT measured.
"""
import argparse
import json
from pathlib import Path
import numpy as np


def measure(raw, fs=1024000, *, search_hz=80000, threshold_db=10):
    if raw.dtype != np.uint8 or raw.ndim != 1 or len(raw)<fs:
        raise ValueError("expected >=1s of raw interleaved RTL I/Q uint8")
    z=(raw[::2].astype(np.float32)-127.5)+1j*(raw[1::2].astype(np.float32)-127.5)
    n=8192
    y=z[:len(z)//n*n].reshape(-1,n)
    p=np.abs(np.fft.fftshift(np.fft.fft(y*np.hanning(n),axis=1),axes=1))**2
    f=np.fft.fftshift(np.fft.fftfreq(n,1/fs))
    search=(abs(f)>1000)&(abs(f)<search_hz)
    q=p[:,search]
    peak_rows=np.max(q,axis=1)
    window_baseline=np.median(peak_rows[:max(10,round(.16*fs/n))])
    q_db=10*np.log10(np.maximum(peak_rows,1e-30)/max(window_baseline,1e-30))
    strongest=int(np.argmax(q_db))
    best_offset=float(f[search][np.argmax(q[strongest])])
    near=abs(f-best_offset)<7500
    near_en=np.sum(p[:,near],axis=1)
    baseline=np.median(near_en[:max(10,round(.16*fs/n))])
    near_db=10*np.log10(np.maximum(near_en,1e-30)/max(baseline,1e-30))
    active=np.flatnonzero(near_db>threshold_db)
    groups=[]
    if len(active):
        start=prev=int(active[0])
        for idx in active[1:]:
            idx=int(idx)
            if idx>prev+1:
                if prev-start+1>=3:groups.append((start,prev))
                start=idx
            prev=idx
        if prev-start+1>=3:groups.append((start,prev))
    bursts=[dict(start_s=round(s*n/fs,3),
                 end_s=round((e+1)*n/fs,3),
                 duration_s=round((e-s+1)*n/fs,3),
                 peak_db=round(float(near_db[s:e+1].max()),2))
            for s,e in groups]
    return {
        "iq_duration_s":round(len(z)/fs,3),
        "carrier_peak_offset_hz":round(best_offset,1),
        "strongest_fft_bin_elevation_db":round(float(q_db[strongest]),2),
        "relative_band_energy_peak_db":round(float(near_db.max()),2),
        "detected_segments":bursts,
        "adc_clip_fraction":round(float(np.mean((raw<=1)|(raw>=254))),8),
        "caution":"FFT power is relative, not calibrated RF power or occupied-bandwidth compliance."
    }


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("iq",type=Path)
    ap.add_argument("--sample-rate",type=int,default=1024000)
    ap.add_argument("--out",type=Path)
    a=ap.parse_args()
    raw=np.load(a.iq,allow_pickle=False,mmap_mode="r")
    result=measure(raw,a.sample_rate)
    if a.out:
        if a.out.exists():raise SystemExit("refusing to overwrite analysis")
        a.out.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))
if __name__=="__main__":main()
