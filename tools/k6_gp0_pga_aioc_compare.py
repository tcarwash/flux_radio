#!/usr/bin/env python3
"""Reproducible offline comparison of physically RF-CRC-valid GP0 mic PGA captures.

- Blind frame sync and dewhitening from actual SDR complex64 IQ;
- 16 phase x 21 clock hypotheses to retry any original CRC failures;
- CRC-checked 48-byte raw data only; NEVER interpolate missing packets;
- Shared-sample comparisons to avoid unequal missing-packet selection;
- Fit tone period in *raw group indices*, not GP0 firmware wall-clock ticks
  (which include up to several milliseconds of ISR/foreground latency).
No SDR, radio, AIOC, serial or PTT access is possible in this tool.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys
import numpy as np
from scipy.optimize import minimize_scalar
from k6_gp0_popcount_air import parse_physical,parse_iq_complex64,assemble,PACKETS,N_SAMPLES,SAMPLES_PER_PACKET
from k6_fsk_sotto_sync_rx import find_frames

def require(ok,why):
    if not ok: raise ValueError(why)

def adapter(wire):
    p=parse_physical(wire)
    return {'msg_id':p['token']%255,'seq':p['seq'],'frames':[]} if p else None

def rescue_missing(iq,missing,physical,identity):
    rescued={}
    for seq in sorted(missing):
        if seq>=len(physical):continue
        match=physical[seq]
        first=max(0,float(match['marker_start_s'])-.055)
        last=float(match['marker_start_s'])+.21
        chunk=iq[int(first*128000):int(last*128000)]
        dense=find_frames(chunk,fs=128000,payload_bytes=66,
                          rate_factors=tuple(np.linspace(.995,1.005,21)),
                          sampling_phases=tuple((j+.5)/16 for j in range(16)),
                          min_correlation=.80,max_frame_candidates=8,unpack_packet=adapter)
        eligible=[]
        for candidate in dense['accepted']:
            p=parse_physical(bytes.fromhex(candidate['raw_payload_hex']))
            if p and p['seq']==seq and (p['token'],p['capture_100us'])==identity:
                eligible.append(p)
        if eligible and len({x['payload'] for x in eligible})==1:
            rescued[seq]=eligible[0]
    return rescued

def extract(path:Path,*,allow_recovery:bool):
    require(path.is_file() and path.stat().st_size>=128000*8 and
            path.stat().st_size<=200*1024*1024,
            'IQ missing or outside safe physical capture size range')
    parsed,summary=parse_iq_complex64(path)
    valid={p['seq']:p for p in parsed if p is not None}
    require(valid,'No physical CRC-valid frames')
    identities={(p['token'],p['capture_100us']) for p in valid.values()}
    require(len(identities)==1,'Conflicting raw RF capture identities')
    identity=next(iter(identities))
    first_pass=len(valid);rescued={}
    if allow_recovery and len(valid)!=PACKETS:
        iq=np.fromfile(path,dtype=np.complex64)
        require(np.isfinite(iq).all(),'IQ has nonfinite data')
        physical=find_frames(iq,fs=128000,payload_bytes=66,
                             rate_factors=(.996,.998,1.,1.002,1.004),
                             min_correlation=.80,max_frame_candidates=186,
                             unpack_packet=adapter)['packets']
        rescued=rescue_missing(iq,set(range(PACKETS))-set(valid),physical,identity)
        for seq,p in rescued.items():
            require(seq not in valid,'Rescue collided with an already CRC-valid packet')
            valid[seq]=p
    require(all((p['token'],p['capture_100us'])==identity and
                p['samples']==N_SAMPLES for p in valid.values()),
            'Recovered RF packets are not the same valid GP0 session')
    idx=np.concatenate([np.arange(seq*SAMPLES_PER_PACKET,seq*SAMPLES_PER_PACKET+len(p['payload']))
                        for seq,p in sorted(valid.items())])
    values=np.concatenate([np.frombuffer(p['payload'],dtype=np.uint8)
                           for seq,p in sorted(valid.items())]).astype(np.float64)
    require(len(idx)==len(np.unique(idx)) and np.all(values>=0) and np.all(values<=64),
            'Bad raw index duplicates or out-of-bound popcounts')
    result={
      'source':str(path),'iq_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
      'first_pass_crc_frames':first_pass,'rescued_crc_sequences':sorted(rescued),
      'crc_unique_frames':len(valid),
      'missing_sequences':sorted(set(range(PACKETS))-set(valid)),
      'genuine_raw_samples':len(idx),'missing_samples':N_SAMPLES-len(idx),
      'capture_ticks_100us':identity[1],
      'timer_estimated_gp0_groups_hz':round(10000*N_SAMPLES/identity[1],3),
      'raw_mean':round(float(values.mean()),5),
      'raw_std':round(float(values.std()),5),
      'raw_min':int(values.min()),'raw_max':int(values.max())
    }
    if len(valid)==PACKETS:
        metadata,raw=assemble([valid[k] for k in range(PACKETS)])
        require(len(raw)==N_SAMPLES,'Invalid apparently complete CRC capture')
        result['strict_complete']=True
        result['raw_sha256']=metadata['raw_popcount_sha256']
    else:
        result['strict_complete']=False
    return result,idx,values

def fit(indices:np.ndarray,values:np.ndarray,cycles_per_group:float)->tuple[float,float,float]:
    t=2*np.pi*indices*cycles_per_group
    a=np.column_stack([np.sin(t),np.cos(t),np.ones(len(indices))])
    c=np.linalg.lstsq(a,values,rcond=None)[0]
    rms=np.sqrt(np.mean((values-a@c)**2))
    return float(np.hypot(c[0],c[1])),float(rms),float(c[2])

def measure(indices,values,*,known_tone_hz=500.):
    require(len(indices)>=1000,'Less than 1k valid raw popcounts')
    # Bound observed GP0 clock to plausible 90..96 kgroup/s. These are
    # raw-domain fitted tone cycles, independent of firmware wall timing.
    limits=(known_tone_hz/96000,known_tone_hz/90000)
    # The residual is *multimodal* across a 90..96 kgroup/s interval.
    # At 2.8 kHz a 44ms capture has ~120 cycles; bounded scalar search
    # alone can lock onto the wrong lobe and falsely show >10dB attenuation.
    # First find the GLOBAL best sine/cosine fit on a dense, actual-index
    # frequency grid; refine only that local minimum (no gap interpolation).
    grid=np.linspace(limits[0],limits[1],601)
    errors=np.asarray([fit(indices,values,float(cyc))[1] for cyc in grid])
    j=int(np.argmin(errors))
    low=float(grid[max(0,j-1)])
    high=float(grid[min(len(grid)-1,j+1)])
    opt=minimize_scalar(lambda cyc:fit(indices,values,cyc)[1],
                        bounds=(low,high),method='bounded',
                        options={'xatol':1e-14})
    require(opt.success,'Tone frequency fit failed')
    best=min((float(opt.fun),float(opt.x)),
             (float(errors[j]),float(grid[j])))
    tone,residual,offset=fit(indices,values,best[1])
    sample_hz=known_tone_hz/best[1]
    return {
      'tone_frequency_generator_hz':known_tone_hz,
      'raw_inferred_gp0_groups_hz':round(sample_hz,2),
      'peak_tone_counts':round(tone,6),
      'residual_rms_counts':round(residual,6),
      'coherent_tone_snr_db':round(float(20*np.log10(tone/np.sqrt(2)/residual)),4),
      'mean_counts':round(offset,5)
    }

def report(captures:dict[int,Path],recover=True):
    require(0 in captures and len(captures)>=2,
            'Need PGA0 baseline and at least one candidate')
    extracted={}
    out={}
    for code,path in sorted(captures.items()):
        row,idx,values=extract(path,allow_recovery=recover)
        row['tone_fit_all_valid']=measure(idx,values)
        extracted[code]=(idx,values)
        out[str(code)]=row
    shared=set(extracted[next(iter(extracted))][0].tolist())
    for idx,values in extracted.values():
        shared.intersection_update(idx.tolist())
    shared_idx=np.array(sorted(shared),dtype=np.int32)
    require(len(shared_idx)>=3500,'Too few same source indices across PGA captures')
    for code,(indices,values) in extracted.items():
        positions=np.searchsorted(indices,shared_idx)
        require(np.array_equal(indices[positions],shared_idx),
                'Shared CRC sample indices not all present')
        out[str(code)]['tone_fit_common_source_indices']=measure(shared_idx,values[positions])
        out[str(code)]['common_source_samples']=len(shared_idx)
    baseline=out['0']['tone_fit_common_source_indices']
    for code in captures:
        m=out[str(code)]['tone_fit_common_source_indices']
        m['vs_pga0_amplitude_gain_db']=round(float(20*np.log10(m['peak_tone_counts']/baseline['peak_tone_counts'])),4)
        m['vs_pga0_residual_change_db']=round(float(20*np.log10(m['residual_rms_counts']/baseline['residual_rms_counts'])),4)
        m['vs_pga0_tone_snr_delta_db']=round(float(m['coherent_tone_snr_db']-baseline['coherent_tone_snr_db']),4)
    return {'method':'physical-RF-CRC-verified raw 500Hz tone in raw-index space',
            'no_missing_samples_fabricated':True,
            'using_common_source_indices_count':len(shared_idx),
            'results':out}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--capture',action='append',required=True,metavar='CODE:IQ.c64')
    p.add_argument('--json-out',required=True,type=Path)
    p.add_argument('--no-local-crc-rescue',action='store_true')
    a=p.parse_args()
    cap={}
    for arg in a.capture:
        name,separator,path=arg.partition(':')
        require(separator==':' and name.isdecimal() and int(name) not in cap,
                'Each capture must be unique CODE:filepath')
        cap[int(name)]=Path(path)
    require(0 in cap and len(cap)>=2,'Need PGA0 baseline and at least one candidate')
    require(not a.json_out.exists(),'Refusing to overwrite existing physical evidence')
    results=report(cap,recover=not a.no_local_crc_rescue)
    with a.json_out.open('x') as f:json.dump(results,f,indent=2,sort_keys=True)
    print(json.dumps(results,indent=2,sort_keys=True))

if __name__=='__main__':
    main()
