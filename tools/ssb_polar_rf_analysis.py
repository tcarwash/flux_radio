#!/usr/bin/env python3
"""Relative SDR metrics for 100ms K6B phase-only/polar test.
Not absolute RF power. 80ms steady window, no IQ automatic time alignment.
"""
import argparse,json
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly
from ssb_twotone_analysis import analyze as twotone_analyze

FS=1024000
RATE=32000
def analyze(iq,window,reference,coarse=-281200.0,noise_window=None):
    z=np.asarray(iq,dtype=np.complex64)
    a=twotone_analyze(z,FS,coarse,reference,window)
    y=resample_poly(z*np.exp(-2j*np.pi*coarse*np.arange(len(z))/FS),1,FS//RATE)
    i,j=round(window[0]*RATE),round(window[1]*RATE)
    q=y[i:j]
    t=np.arange(len(q))/RATE
    # Coarse y was shifted by -coarse, whereas twotone analyze removes
    # native reference + DIAL. Reconstruct 800Hz RF coordinate in y.
    f800=a['native_reference_baseband_hz']-coarse+600+a['measured']['tones']['800']['peak_hz']
    f1300=f800+500.
    A1=np.mean(q*np.exp(-2j*np.pi*f800*t))
    A2=np.mean(q*np.exp(-2j*np.pi*f1300*t))
    e=np.abs(q)
    E=np.mean((e-e.mean())*np.exp(-2j*np.pi*500*t))*2
    phase_delta=float(np.angle(E*np.conj(A2/A1))) if abs(E) else None
    noise_info={}
    if noise_window is not None:
        ni,nj=round(noise_window[0]*RATE),round(noise_window[1]*RATE)
        nw=y[ni:nj]
        nfft=65536;fr=np.fft.fftfreq(nfft,1/RATE)
        Pq=np.abs(np.fft.fft(q*np.hanning(len(q)),nfft))**2
        Pn=np.abs(np.fft.fft(nw*np.hanning(len(nw)),nfft))**2
        scale=(len(q)/max(len(nw),1))**2
        usb=Pq[(fr>=300)&(fr<=2700)].sum()
        lsb=Pq[(fr<=-300)&(fr>=-2700)].sum()
        lsb_n=Pn[(fr<=-300)&(fr>=-2700)].sum()*scale
        noise_info={
            'noise_window_s':list(map(float,noise_window)),
            'noise_floor_usb_lsb_limit_db':float(10*np.log10(usb/max(lsb_n,1e-30))),
            'noise_corrected_usb_lsb_db':float(10*np.log10(usb/max(lsb-lsb_n,1e-30))),
            'lsb_noise_fraction':float(min(1.0,lsb_n/max(lsb,1e-30))),
        }
    return {
      'window_s':list(map(float,window)),
      'native_reference_baseband_hz':a['native_reference_baseband_hz'],
      'measured':a['measured'],
      **noise_info,
      'envelope_500hz_amplitude_over_mean':float(abs(E)/e.mean()),
      'envelope_p95_over_p5_db':float(20*np.log10(np.quantile(e,.95)/np.quantile(e,.05))),
      'envelope_vs_beat_phase_deg':float(np.degrees(phase_delta)) if phase_delta is not None else None,
      'envelope_vs_beat_equiv_lag_ms':float(-phase_delta/(2*np.pi*500)*1000) if phase_delta is not None else None,
      'phase_tone_1300_over_800_amplitude':float(abs(A2/A1)),
      'note':'Envelope phase relative measured second/first RF tone ratio; approximate relative lag, confounded by AM-PM and carrier phase error; not hardware transition edge measurement.'
    }
def main():
    p=argparse.ArgumentParser();p.add_argument('iq',type=Path)
    p.add_argument('--window',type=float,nargs=2,required=True)
    p.add_argument('--ref',nargs=2,type=float,required=True)
    p.add_argument('--noise',nargs=2,type=float,default=None)
    a=p.parse_args()
    print(json.dumps(analyze(np.fromfile(a.iq,np.complex64),a.window,a.ref,noise_window=a.noise),indent=2))
if __name__=='__main__':main()
