#!/usr/bin/env python3
"""Offline-only replay of *actual compiled C AGC* on RF CRC-gated PCM and speech.

Physical rows preserve source RF identity and use the true firmware Rust
GP0 decimator. Speech rows use upstream reference FLAC reduced in level;
THEY ARE NOT recordings of the K6 mic. No radio I/O or TX.
"""
from __future__ import annotations
import argparse
import ctypes
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
import wave
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from k6_gp0_pga_aioc_compare import extract
from k6_gp0_noise_filter_model import compile_variants,run


def compile_agc(folder:Path):
    source='''#include "sotto_gp0_agc.h"
    void agc_reset(gp0_agc_t *s){gp0_agc_init(s);}
    void agc_80(gp0_agc_t *s,int16_t *pcm){gp0_agc_block(s,pcm);}
    '''
    dest=folder/'agc.so'
    subprocess.run(['gcc','-O2','-std=c11','-Wall','-Wextra','-Werror',
                    '-shared','-fPIC','-I'+str(ROOT/'c/k6/mod'),'-x','c','-',
                    '-o',str(dest)],input=source.encode(),capture_output=True,
                    check=True,timeout=15)
    lib=ctypes.CDLL(str(dest))
    lib.agc_reset.argtypes=[ctypes.POINTER(ctypes.c_uint16)]
    lib.agc_80.argtypes=[ctypes.POINTER(ctypes.c_uint16),ctypes.POINTER(ctypes.c_int16)]
    return lib


def level(x):
    v=x.astype('f8')/32768
    return {'samples':len(x),'duration_s':round(len(x)/8000,4),
            'rms_dbfs':round(20*np.log10(max(np.sqrt(np.mean(v*v)),1e-12)),2),
            'peak_dbfs':round(20*np.log10(max(np.max(np.abs(v)),1e-12)),2),
            'clipped':int(np.sum((x>=32767)|(x<=-32768))),
            'mean_abs_counts':round(float(np.mean(np.abs(x.astype('i4')))),1)}


def agc(lib,x):
    x=np.asarray(x,dtype='<i2');n=len(x)//80*80
    x=x[:n].copy();out=x.copy();state=ctypes.c_uint16()
    lib.agc_reset(ctypes.byref(state));levels=[]
    for j in range(0,n,80):
        b=out[j:j+80]
        lib.agc_80(ctypes.byref(state),b.ctypes.data_as(ctypes.POINTER(ctypes.c_int16)))
        levels.append(int(state.value))
    return x,out,np.array(levels,dtype=np.int16)


def longest_crc_run(path):
    proof,idx,v=extract(path,allow_recovery=False)
    spans=[];s=0
    for i in range(1,len(idx)+1):
        if i==len(idx) or idx[i]!=idx[i-1]+1:
            spans.append((s,i));s=i
    a,b=max(spans,key=lambda x:x[1]-x[0])
    assert b-a>=2000
    return proof,idx[a:b],v[a:b]


def speech_reference(path):
    p=subprocess.run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error',
                      '-i',str(path),'-ac','1','-ar','8000','-f','s16le','-'],
                      capture_output=True,timeout=40,check=True)
    arr=np.frombuffer(p.stdout,dtype='<i2')
    if len(arr)<8000*5:raise ValueError('Expected 5s or more of reference speech')
    return arr.copy()


def wav(path,x):
    with path.open('xb') as f:
        with wave.open(f,'wb') as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000)
            w.writeframes(np.asarray(x,dtype='<i2').tobytes())


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--evidence',type=Path,required=True)
    ap.add_argument('--capture',action='append',required=True,help='label:path to IQ')
    ap.add_argument('--reference',action='append',required=True,help='label:path to original16 FLAC')
    a=ap.parse_args()
    a.evidence.mkdir(exist_ok=False,parents=True)
    results={'format':1,'offline_only':True,'agc_c_source':str(ROOT/'c/k6/mod/sotto_gp0_agc.h'),
             'physical_group_data_are_crc_gated':True,'voice_sources_are_reference_not_k6':True,
             'capture_s':{},'reference_speech':{}}
    with tempfile.TemporaryDirectory(prefix='gp0-agc-') as folder:
        temp=Path(folder);lib=compile_agc(temp)
        dec=compile_variants(temp)['legacy']
        for item in a.capture:
            label,path=item.split(':',1)
            evidence=Path(path)
            proof,idx,groups=longest_crc_run(evidence)
            pcm=run(dec,groups.astype('u1'))
            before,after,gains=agc(lib,pcm)
            wav(a.evidence/(label+'-before.wav'),before)
            wav(a.evidence/(label+'-agc.wav'),after)
            results['capture_s'][label]={
                'iq_sha256':proof['iq_sha256'],
                'crc_frames':proof['crc_unique_frames'],
                'crc_real_groups':int(len(idx)),
                'source_start_index':int(idx[0]),'source_last_index':int(idx[-1]),
                'pcm_decimator':'pinned firmware Rust legacy, 7500/87260 clock',
                'pcm_before':level(before),'pcm_after':level(after),
                'gain_initial_q8':int(gains[0]),'gain_final_q8':int(gains[-1])}
        for item in a.reference:
            label,path=item.split(':',1)
            source=Path(path)
            clean=speech_reference(source)
            # Model deliberately weak incoming audio, NOT an AIOC/K6 capture.
            lowered=np.round(clean.astype('f8')*.25).clip(-32768,32767).astype('<i2')
            before,after,gains=agc(lib,lowered)
            wav(a.evidence/(label+'-reference-weak.wav'),before)
            wav(a.evidence/(label+'-agc.wav'),after)
            results['reference_speech'][label]={
                'reference_flac_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
                'input_scale':0.25,'no_added_mic_noise':True,
                'pcm_before':level(before),'pcm_after':level(after),
                'gain_initial_q8':int(gains[0]),'gain_final_q8':int(gains[-1]),
                'gain_min_q8':int(gains.min()),'gain_max_q8':int(gains.max())}
    (a.evidence/'summary.json').write_text(json.dumps(results,indent=2,sort_keys=True)+'\n')
    print(json.dumps(results,indent=2,sort_keys=True))

if __name__=='__main__':main()
