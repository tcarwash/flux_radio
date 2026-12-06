#!/usr/bin/env python3
"""CRC-gated physical AIOC GP0 -> actual Rust dec_push comparison, offline only.

Use only the longest ORIGINAL consecutive source-index region common to all
captures. Never pad missing RF data, resample raw counts, or contact hardware.
An AA3 improvement here does NOT qualify queue/IRQ behavior on physical K6.
"""
from __future__ import annotations
import argparse
import json
import math
import subprocess
from pathlib import Path
import tempfile
import numpy as np
from k6_gp0_pga_aioc_compare import extract,measure
from k6_gp0_noise_filter_model import compile_variants,run,SOURCE,build_runner
from k6_gp0_fidelity_lab import candidate_source,late_box_source


def longest_common(indices):
    common=sorted(set.intersection(*(set(i.tolist()) for i in indices)))
    if not common:raise ValueError('No shared RF-valid samples')
    best=(0,0);start=0
    for j in range(1,len(common)+1):
        if j==len(common) or common[j]!=common[j-1]+1:
            if j-start>best[1]-best[0]:best=(start,j)
            start=j
    indices=np.asarray(common[best[0]:best[1]],dtype=np.int32)
    if len(indices)<2000:raise ValueError('Insufficient common CRC-valid consecutive raw groups')
    return indices


def fit_pcm(y,hz,fs,trim=20):
    data=y.astype(float)[trim:]/32768
    if len(data)<150:raise ValueError('Not enough output PCM for fit')
    t=np.arange(trim,len(y))/fs
    A=np.column_stack((np.sin(2*np.pi*hz*t),np.cos(2*np.pi*hz*t),np.ones(len(t))))
    coeff=np.linalg.lstsq(A,data,rcond=None)[0]
    amp=float(np.hypot(*coeff[:2]))
    residual=float(np.std(data-A@coeff))
    return {'pcm_samples':len(y),'fitted_tone_peak_fullscale':round(amp,6),
            'residual_rms_fullscale':round(residual,6),
            'tone_snr_db':round(20*math.log10((amp/math.sqrt(2))/residual),3),
            'pcm_peak_fullscale':round(float(np.max(np.abs(y))/32768),6),
            'clipped_samples':int(np.count_nonzero((y<=-32768)|(y>=32767)))}


def compile_extra_filters(folder, programs):
    """Host-only bounded low-order alternatives. Never build an MCU image."""
    source=build_runner(SOURCE.read_text())
    options={'fir3_triangle':lambda:candidate_source(source,kernel=(1,2,1)),
             'fir5_binomial':lambda:candidate_source(source,kernel=(1,4,6,4,1)),
             'fir5_box':lambda:candidate_source(source,kernel=(1,1,1,1,1)),
             'fir7_box_late':lambda:late_box_source(source,7)}
    for name,make in options.items():
        rust=folder/(name+'.rs');rust.write_text(make())
        executable=folder/name
        subprocess.run(['rustc','--edition=2021','-O',
              '--cfg','k6_sotto_gp0_fast_isr','--cfg','k6_sotto_gp0_clock_7500',
              str(rust),'-o',str(executable)],check=True,timeout=50,capture_output=True)
        programs[name]=executable
    return programs


def audit(entries,extras=False):
    captures={}
    for hz,path in entries:
        row,idx,val=extract(path,allow_recovery=False)
        captures[hz]=(row,idx,val)
    common=longest_common([v[1] for v in captures.values()])
    result={'offline_only':True,'actual_firmware_rust_dec_push':True,
            'source_index_start_inclusive':int(common[0]),
            'source_index_end_exclusive':int(common[-1])+1,
            'contiguous_original_samples':len(common),
            'no_missing_samples_reconstructed':True,
            'clock_numerator':7500,'clock_denominator':87260,'captures':{}}
    with tempfile.TemporaryDirectory(prefix='gp0-physical-rust-') as temp:
        programs=compile_variants(Path(temp))
        if extras:compile_extra_filters(Path(temp),programs)
        for hz,(row,idx,values) in sorted(captures.items()):
            chosen=values[np.searchsorted(idx,common)].astype(np.uint8)
            assert np.array_equal(idx[np.searchsorted(idx,common)],common)
            fitted=measure(idx,values,known_tone_hz=hz)
            fs=fitted['raw_inferred_gp0_groups_hz']*7500/87260
            modes={name:fit_pcm(run(exe,chosen),hz,fs) for name,exe in programs.items()}
            for name,item in modes.items():
                item['snr_delta_vs_legacy_db']=round(item['tone_snr_db']-modes['legacy']['tone_snr_db'],3)
                item['tone_delta_vs_legacy_db']=round(20*math.log10(item['fitted_tone_peak_fullscale']/modes['legacy']['fitted_tone_peak_fullscale']),3)
            result['captures'][str(hz)]={'iq_sha256':row['iq_sha256'],
                'crc_unique_frames':row['crc_unique_frames'],
                'groups_from_rf':row['genuine_raw_samples'],
                'estimated_gp0_rate_hz':fitted['raw_inferred_gp0_groups_hz'],
                'effective_pcm_rate_hz':round(fs,3),'modes':modes}
    return result


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--capture',action='append',required=True,help='TONE_HZ:/path/iq.c64')
    ap.add_argument('--json-out',type=Path,required=True)
    ap.add_argument('--extra-filters',action='store_true',help='Compile offline short FIR candidates')
    a=ap.parse_args()
    if a.json_out.exists():ap.error('Refusing to overwrite physical evidence')
    captures=[]
    for item in a.capture:
        hz,p=item.split(':',1)
        if not hz.isdecimal() or not 100<=int(hz)<=3500:ap.error('Invalid tone Hz')
        captures.append((float(hz),Path(p)))
    if len(set(x[0] for x in captures))!=len(captures):ap.error('Duplicate tones')
    result=audit(captures,extras=a.extra_filters)
    with a.json_out.open('x') as f:json.dump(result,f,indent=2,sort_keys=True)
    print(json.dumps(result,indent=2,sort_keys=True))

if __name__=='__main__':main()
