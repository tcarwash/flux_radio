#!/usr/bin/env python3
"""Detect RF-harmonic candidates in one bounded two-dot CW bench capture.

This is an uncalibrated receive-side detector; it does not measure harmonic
suppression or prove a spurious component originates inside the transmitter.
No RF devices or radios are opened.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


def analyze(raw_path: Path, metadata_path: Path, run_path: Path,
            *, fundamental_hz: float, threshold_db: float = 12.0) -> dict:
    meta = json.loads(metadata_path.read_text())
    run = json.loads(run_path.read_text())
    if meta['fs'] != 1024000 or meta['center_hz'] not in (892200000,892270000,1338200000):
        raise ValueError('unexpected capture center or sample rate')
    if not (run.get('tx_attempted')
            and meta['start_epoch'] < run['module_start_epoch'] < meta['end_epoch']):
        raise ValueError('no verified overlapping module launch')
    if not (np.isfinite(fundamental_hz) and 445800000 < fundamental_hz < 446200000):
        raise ValueError('invalid physical fundamental frequency reference')
    with raw_path.open('rb') as f:
        checksum=hashlib.file_digest(f,'sha256').hexdigest()
    if checksum != meta['sha256']:
        raise ValueError('IQ SHA256 mismatch')
    b = np.memmap(raw_path, mode='r', dtype=np.uint8)
    if len(b) != meta['sample_bytes'] or len(b) % 2:
        raise ValueError('IQ size mismatch')
    fs=1024000
    nfft=8192
    df=fs/nfft
    multiplier=2 if meta['center_hz']<1000000000 else 3
    predicted=multiplier*fundamental_hz
    freq=np.fft.fftfreq(nfft,1/fs)+meta['center_hz']
    band=np.flatnonzero(abs(freq-predicted)<6000)
    noise=np.flatnonzero((abs(freq-predicted)>50000)&(abs(freq-predicted)<120000))
    if len(band)<20 or len(noise)<100:
        raise ValueError('predicted frequency outside captured passband')
    window=np.hanning(nfft)
    n=len(b)//2
    times=[]
    snr=[]
    peaks=[]
    clip=[]
    launch=run['module_start_epoch']
    for i in range(0,n-nfft+1,nfft):
        sl=b[2*i:2*(i+nfft)]
        x=(sl[::2].astype(np.float32)-127.5) + 1j*(sl[1::2].astype(np.float32)-127.5)
        power=abs(np.fft.fft(x*window))**2
        top=band[np.argmax(power[band])]
        times.append(float(meta['start_epoch']+(i+nfft/2)/fs-launch))
        snr.append(10*np.log10(max(power[top],1e-15)/max(np.median(power[noise]),1e-15)))
        peaks.append(freq[top])
        clip.append(float(np.mean((sl<=1)|(sl>=254))))
    times=np.asarray(times)
    snr=np.asarray(snr)
    peaks=np.asarray(peaks)
    clip=np.asarray(clip)
    idle=(times>-3.0)&(times<-.4)
    valid=(times>0.0)&(times<2.5)
    if idle.sum()<40 or valid.sum()<50:
        raise ValueError('insufficient before and after samples')
    background=float(np.median(snr[idle]))
    active=(snr>background+threshold_db)&valid
    intervals=[]
    start=None
    for i,is_on in enumerate(active):
        if is_on and start is None:start=i
        if start is not None and (not is_on or i==len(active)-1):
            stop=i if not is_on else i+1
            if stop-start>=2:
                intervals.append(dict(
                    start_rel_s=round(float(times[start]-nfft/(2*fs)),4),
                    end_rel_s=round(float(times[stop-1]+nfft/(2*fs)),4),
                    duration_ms=round(float((stop-start)*nfft/fs*1000),2),
                    peak_snr_db=round(float(max(snr[start:stop])),2),
                    peak_measured_hz=round(float(np.median(peaks[start:stop])),2),
                    clipped_fraction_max=float(np.max(clip[start:stop]))))
            start=None
    # Require two CW pulses, ~240 ms spacing, and limited amplitude clipping.
    # This prevents a lone noise impulse from qualifying a two-dot message.
    two_dots=(len(intervals)==2
              and .15<intervals[1]['start_rel_s']-intervals[0]['start_rel_s']<.35
              and all(.025<=x['duration_ms']/1000<=.105 for x in intervals)
              and all(x['clipped_fraction_max']<.01 for x in intervals))
    return dict(kind='RX-only CW harmonic correlation, not transmitter dBc',
        harmonic=multiplier,predicted_receiver_hz=round(predicted,2),
        tune_hz=meta['center_hz'],gain_tenth_db=meta['gain_tenth_db'],
        observed_background_snr_db=round(background,2),
        threshold_above_background_db=threshold_db,
        max_window_snr_db=round(float(max(snr[valid])),2),
        max_adc_clipped_fraction=float(np.max(clip)),
        observed_intervals=intervals,
        two_dot_harmonic_candidate=bool(two_dots),
        completion_ack_received=bool(run.get('tx_success',False)),
        transmitter_harmonic_compliance_proven=False,
        input_sha256=checksum)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--raw',type=Path,required=True)
    p.add_argument('--meta',type=Path,required=True)
    p.add_argument('--run',type=Path,required=True)
    p.add_argument('--fundamental-hz',type=float,required=True)
    p.add_argument('--out',type=Path)
    a=p.parse_args(argv)
    result=analyze(a.raw,a.meta,a.run,fundamental_hz=a.fundamental_hz)
    if a.out:
        with a.out.open('x') as f:
            json.dump(result,f,indent=2)
            f.write('\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
