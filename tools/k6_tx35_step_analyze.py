#!/usr/bin/env python3
"""Offline first-step TX-35 RF IQ contrast analysis (NO radio/SDR control).

Only analyzes an externally captured, SHA256-verified unsigned-8 interleaved
I/Q file. Declared sample indices must come from independent bench timing.
A synthetic waveform MUST be labeled synthetic. Never asserts conducted RF
power, operator authorization, PA fidelity, or TX-35 hardware qualification.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np


NAMES=('off_before','baseline','down','restored','off_after')


def _intervals(data, samples):
    edges=data.get('windows_samples')
    if not isinstance(edges,dict) or set(edges)!=set(NAMES):
        raise ValueError('required windows: '+', '.join(NAMES))
    out={}
    previous=-1
    for name in NAMES:
        pair=edges[name]
        if not isinstance(pair,list) or len(pair)!=2 or any(type(x)!=int for x in pair):
            raise ValueError('windows must be [start,end] sample indices')
        start,end=pair
        if start<previous or end<=start or end>samples or end-start<24000:
            raise ValueError(f'overlapping/too-short/out-of-range {name} window')
        previous=end
        out[name]=(start,end)
    return out


def _capture(manifest:Path):
    data=json.loads(manifest.read_text())
    if type(data)!=dict or data.get('schema')!=1:
        raise ValueError('TX35 schema 1 object required')
    if data.get('source_kind') not in ('synthetic','operator_declared_rf'):
        raise ValueError('source_kind must label synthetic vs operator-declared RF')
    setup=data.get('capture',{})
    if not isinstance(setup,dict):raise ValueError('capture must be object')
    rate=setup.get('sample_rate_hz')
    center=setup.get('center_hz')
    if type(rate)!=int or rate!=1024000:
        raise ValueError('only tested 1.024 MSPS captures supported')
    if type(center)!=int or abs(center-446250000)>500000:
        raise ValueError('unexpected center frequency')
    if setup.get('agc_disabled') is not True or type(setup.get('gain_tenth_db'))!=int:
        raise ValueError('receiver AGC and fixed gain must be stated')
    if data.get('nominal_tx_hz')!=446000000:
        raise ValueError('pilot restricted to 446 MHz')
    iq_name=setup.get('raw_iq_u8')
    if not isinstance(iq_name,str) or not iq_name or Path(iq_name).is_absolute() or '..' in Path(iq_name).parts:
        raise ValueError('IQ path must be local, relative')
    src=manifest.parent/iq_name
    if src.suffix not in ('.raw','.u8','.bin'):
        raise ValueError('expected interleaved u8 raw IQ')
    iq=np.memmap(src,dtype=np.uint8,mode='r')
    if len(iq)%2 or len(iq)<2*rate or len(iq)>2*rate*20:
        raise ValueError('IQ length outside 1..20 seconds')
    with src.open('rb') as stream:
        sha=hashlib.file_digest(stream,'sha256').hexdigest()
    if sha!=setup.get('sha256'):
        raise ValueError('IQ SHA256 mismatch')
    n=len(iq)//2
    windows=_intervals(data,n)
    if data['source_kind']=='operator_declared_rf':
        # Declarations do not prove physical provenance or calibration.
        for k in ('dummy_load_confirmed','attenuation_path_verified','tx_off_postflight',
                  'module_completion_received','raw_event_timestamps_verified'):
            if data.get(k) is not True:
                raise ValueError(f'physical input missing required {k} declaration')
        if type(data.get('attenuation_db')) not in (float,int) or not 0<data['attenuation_db']<=120:
            raise ValueError('physical input missing finite positive attenuation')
        if not math.isfinite(data['attenuation_db']):
            raise ValueError('nonfinite attenuation')
    return data,setup,iq,windows,sha


def analyze(path:Path):
    doc,meta,iq,win,sha=_capture(path)
    fs=meta['sample_rate_hz']
    n=len(iq)//2
    def part(name):
        a,b=win[name]
        d=iq[2*a:2*b]
        return d[::2].astype(np.float32)-127.5 + 1j*(d[1::2].astype(np.float32)-127.5)
    baseline=part('baseline')
    nfft=2**17
    raw=baseline[:min(len(baseline),int(fs*.075))]
    fft=np.abs(np.fft.fft(raw*np.hanning(len(raw)),nfft))**2
    hz=np.fft.fftfreq(nfft,1/fs)
    target=doc['nominal_tx_hz']-meta['center_hz']
    search=np.flatnonzero(abs(hz-target)<60000)
    if len(search)<100:raise ValueError('carrier outside capture')
    coarse=float(hz[search[np.argmax(fft[search])]])
    idx=np.arange(len(baseline),dtype=np.float64)
    bmix=baseline*np.exp(-2j*np.pi*coarse*idx/fs)
    # Refine residual CFO from coherent means of separated baseline
    # quarters. Adjacent-sample phase-differences are biased/noisy at
    # modest ADC SNR and can masquerade as AM-to-PM phase changes.
    quarter=len(bmix)//4
    if quarter<4096:raise ValueError('baseline too short for coherent phase')
    left=np.mean(bmix[:quarter])
    right=np.mean(bmix[3*quarter:4*quarter])
    residual=float(np.angle(right*np.conj(left))*fs/
                   (2*np.pi*3*quarter))
    freq=coarse+residual
    means={}
    noise={}
    clipping={}
    for name in NAMES:
        a,b=win[name]
        z=part(name)
        i=np.arange(a,b,dtype=np.float64)
        z=z*np.exp(-2j*np.pi*freq*i/fs)
        means[name]=complex(np.mean(z))
        noise[name]=float(np.mean(abs(z)**2))
        rawbits=iq[2*a:2*b]
        clipping[name]=float(np.mean((rawbits<=1)|(rawbits>=254)))
    # Segment-wise carrier amplitudes. These are *receive-side* phasor
    # averages, not calibrated RF output powers.
    amp={n:float(abs(v)) for n,v in means.items()}
    floor=max(noise['off_before'],noise['off_after'])
    def above_floor(name):
        return 10*np.log10(max(amp[name]**2,1e-14)/max(floor,1e-14))
    baseline_snr=above_floor('baseline')
    valid=(baseline_snr>=12 and max(clipping.values())<0.01
        and amp['baseline']>0 and amp['restored']>0)
    def ratio(name):
        return float(20*np.log10(max(amp[name],1e-12)/max(amp['baseline'],1e-12)))
    phase_shift=float(np.degrees(np.angle(means['down']*np.conj(means['baseline']))))
    recovered_phase=float(np.degrees(np.angle(means['restored']*np.conj(means['baseline']))))
    return dict(kind='TX35 first-step receiver IQ witness; NOT conducted power',
        provenance=doc['source_kind'],physical_rf_independently_verified=False,
        actual_tx_step_hardware_qualified=False,
        commanded_reg19='0x1041 -> 0x1040 -> 0x1041',
        iq_sha256=sha,iq_samples=n,
        receiver_center_hz=meta['center_hz'],
        estimated_receiver_carrier_hz=round(meta['center_hz']+freq,2),
        frequency_error_versus_nominal_hz=round(meta['center_hz']+freq-doc['nominal_tx_hz'],2),
        baseline_above_off_floor_db=round(float(baseline_snr),2),
        peak_adc_clipped_fraction=round(max(clipping.values()),6),
        down_amplitude_relative_db=round(ratio('down'),2),
        restored_amplitude_relative_db=round(ratio('restored'),2),
        down_carrier_phase_relative_deg=round(phase_shift,2),
        restored_carrier_phase_relative_deg=round(recovered_phase,2),
        receiver_contrast_measurable=bool(valid),
        independent_command_timebase_confirmed=False,
        no_calibrated_absolute_power=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('manifest',type=Path)
    p.add_argument('--out',type=Path)
    a=p.parse_args()
    try:r=analyze(a.manifest)
    except (ValueError,OSError,TypeError,KeyError,MemoryError) as exc:p.error(str(exc))
    if a.out:
        with a.out.open('x') as f:json.dump(r,f,indent=2);f.write('\n')
    print(json.dumps(r,indent=2))


if __name__=='__main__':main()
