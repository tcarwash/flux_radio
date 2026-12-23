#!/usr/bin/env python3
"""Extract averaged PA-off FD6818B REG36 response from existing RF IQ.

Uses 2.75ms approximate write cadence inferred from SDR. No extra RF test.
The time coordinate is relative to waveform-fitted *software* cadence, NOT
an observed SPI clock/register edge. Adjacent high-code plateaus establish
complex carrier level/phase references. Report amplitude response in relative
complex RF volts, not absolute RF output power.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.signal import resample_poly
from ssb_complex_gain_analysis import FS,RATE,DYNAMIC_V2

GRID_US=np.arange(-1500,4200+1,31.25)
GRID_S=GRID_US*1e-6

def _interpolate(y,x):
    i=np.arange(len(y),dtype=float)/RATE
    return np.interp(x,i,y.real)+1j*np.interp(x,i,y.imag)

def _phasor_near(y,second,half_ms=.35):
    i=round(second*RATE);n=round(half_ms*1e-3*RATE)
    return complex(np.mean(y[i-n:i+n]))

def group_responses(raw,alignment):
    z=np.asarray(raw,np.complex64)
    y=resample_poly(z*np.exp(2j*np.pi*281200*np.arange(len(z))/FS),1,FS//RATE)
    # Deliberately mild smoothing: 2x31us Gaussian is much shorter than 2ms steps.
    yy=gaussian_filter1d(y.real.astype(float),2)+1j*gaussian_filter1d(y.imag.astype(float),2)
    start=float(alignment['start_s']);period=float(alignment['step_period_s'])
    if not (.0022<period<.0033) or not (.88<start<.96):
        raise ValueError('unexpected RF code-cadence alignment')
    rows={c:[] for c in (0x1a,0x12,0x0a)}
    for i in range(2,len(DYNAMIC_V2)-1,2):
        code=DYNAMIC_V2[i]
        assert DYNAMIC_V2[i-1]==DYNAMIC_V2[i+1]==0x22
        tc=start+i*period
        prev=tc-period*.5
        nxt=tc+period*1.5
        # These are the centers of adjacent 0x22 high reference plateaus.
        cp=_phasor_near(yy,prev);cn=_phasor_near(yy,nxt)
        if not (abs(cp)>1e-5 and abs(cn)>1e-5):raise ValueError('RF ref weak')
        driftphase=np.angle(cn*np.conj(cp))
        t=tc+GRID_S
        frac=(t-prev)/(nxt-prev)
        phase=np.angle(cp)+frac*driftphase
        mag=np.exp(np.log(abs(cp))+frac*(np.log(abs(cn))-np.log(abs(cp))))
        baseline=mag*np.exp(1j*phase)
        measured=_interpolate(yy,t)
        ratio=measured/baseline
        rows[code].append(ratio)
    return {f'0x{code:02x}':np.array(rows[code]) for code in rows}

def crossing(grid,values,level,low,high,kind):
    sel=np.flatnonzero((grid>=low)&(grid<=high))
    a=np.asarray(values)[sel]
    if kind=='down':hit=np.flatnonzero((a[:-1]>level)&(a[1:]<=level))
    else:hit=np.flatnonzero((a[:-1]<level)&(a[1:]>=level))
    if not len(hit):return None
    j=int(hit[0]);x1,x2=grid[sel[j]],grid[sel[j+1]]
    y1,y2=a[j],a[j+1]
    return float(x1+(level-y1)*(x2-x1)/(y2-y1))

def summarize(responses):
    ans={}
    for code,seq in responses.items():
        v=np.mean(seq,axis=0)
        amp=abs(v)
        smoothed=gaussian_filter1d(amp,2)
        hi=float(np.median(smoothed[(GRID_US>=-1480)&(GRID_US<=-1250)]))
        # Low plateau is stage-dependent: 0x1A settles quickly, but
        # lower 0x0A continues decreasing until the next high transition.
        lows={'0x1a':(350,900),'0x12':(1000,1450),'0x0a':(1550,1950)}
        l0,l1=lows[code]
        lo=float(np.median(smoothed[(GRID_US>=l0)&(GRID_US<=l1)]))
        amplitude=(hi-lo)
        if amplitude<=.015:raise ValueError('unexpected little RF gain modulation '+code)
        # 10-90 transitions based on observed high/low, not hypothetical
        # fully settled levels; references may already be trending.
        def down(f):return crossing(GRID_US,smoothed,hi-f*amplitude,-1490,1850,'down')
        u0,u1={'0x1a':(900,3000),'0x12':(1300,3600),'0x0a':(1900,4100)}[code]
        def up(f):return crossing(GRID_US,smoothed,lo+f*amplitude,u0,u1,'up')
        dt10,dt90=down(.1),down(.9)
        ut10,ut90=up(.1),up(.9)
        phi=np.angle(v)
        intervals=[(-1300,-1000),(-350,-50),(200,500),(800,1100),(1400,1700),(2050,2350),(2750,3050),(3400,3700)]
        anchors={}
        for a,b in intervals:
            mask=(GRID_US>=a)&(GRID_US<=b)
            anchors[f'{a:+d}..{b:+d}us']={
               'relative_rf_voltage_db':float(20*np.log10(max(abs(np.mean(v[mask])),1e-9))),
               'relative_carrier_phase_deg':float(np.degrees(np.angle(np.mean(v[mask])))),
               'normalized_amplitude':float(np.mean(smoothed[mask]))}
        ans[code]={
            'n_pulses':int(len(seq)),
            'effective_low_db':float(20*np.log10(lo/hi)),
            'mean_ref_voltage_fraction':hi,
            'mean_low_voltage_fraction':lo,
            'down_10pct_crossing_relative_us':dt10,
            'down_90pct_crossing_relative_us':dt90,
            'down_10to90_us':None if dt10 is None or dt90 is None else dt90-dt10,
            'up_10pct_crossing_relative_us':ut10,
            'up_90pct_crossing_relative_us':ut90,
            'up_10to90_us':None if ut10 is None or ut90 is None else ut90-ut10,
            'anchor_samples':anchors,
            'phase_at_low_deg':float(np.degrees(np.angle(np.mean(v[(GRID_US>=1400)&(GRID_US<=1700)])))),
            'phase_at_high_after_deg':float(np.degrees(np.angle(np.mean(v[(GRID_US>=3500)&(GRID_US<=3800)]))))}
    return ans

def run(raw,fit):
    responses=group_responses(raw,fit)
    data=summarize(responses)
    return {'data_source':'existing real K6B SDR IQ with no additional physical transmit',
        'gain_cadence_alignment':{'start_s':fit['start_s'],'step_period_s':fit['step_period_s']},
        'grid_us':GRID_US.tolist(),
        'per_code':data,
        'model_limits':['Relative RF timing referenced to previously fitted pattern, not actual register-write edge',
                        'Adjacent 0x22 high references may themselves still be settling',
                        'Only 5-6 repetitions from one previous capture; not multiple independent experimental sessions',
                        'Gaussian IQ smoothing sigma=62.5us, decimation may suppress very fast transients',
                        'Percentile crossings relative observed temporary low, not fully settled PA-off steady gain',
                        'Phase drift inferred by short local reference phasor interpolation',
                        'No calibrated RF power or radiated spectrum measurement']}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('iq',type=Path);p.add_argument('alignment',type=Path)
    p.add_argument('--out',type=Path);p.add_argument('--curves',type=Path)
    a=p.parse_args()
    f=json.loads(a.alignment.read_text())['stage2']
    raw=np.fromfile(a.iq,np.complex64)
    result=run(raw,f)
    s=json.dumps(result,indent=2)+'\n'
    if a.out:a.out.write_text(s)
    else:print(s)
    if a.curves:
        curves=group_responses(raw,f)
        np.savez_compressed(a.curves,grid_us=GRID_US,**curves)
if __name__=='__main__':main()
