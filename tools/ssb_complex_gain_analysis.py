#!/usr/bin/env python3
"""Physical PA-off REG36 complex RF gain: repeat-reference and transient analysis.

All transition times are inferred from SDR envelope matching, not sampled RFIC
bus edges. Values are relative carrier phasors, not conducted RF power.
"""
import argparse,json
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly
from scipy.ndimage import gaussian_filter1d

FS=1024000
RATE=32000
PLATEAU=([0x22,0x1a,0x22,0x12,0x22,0x0a]*3)
DYNAMIC=sum(([low,0x22]*12 for low in (0x1a,0x12,0x0a)),[])
DYNAMIC_V2=sum(([low,0x22]*6 for low in (0x1a,0x12,0x0a)),[])
LEVEL_DB={0x22:0.0,0x1a:-.6375,0x12:-3.4046,0x0a:-11.1363}
def db(x):
 return float(20*np.log10(max(float(x),1e-15)))

def mean_sd(x):
 x=np.asarray(x,float)
 return {'mean':float(x.mean()),'std':float(x.std()),'count':len(x)}

def align(y,codes,start_bounds,period_bounds):
    """Fit known code order and cadence to a complex-IQ magnitude time line."""
    m=gaussian_filter1d(abs(y),sigma=4.0)
    cum=np.r_[0,np.cumsum(m)]
    def magnitudes(mid,half=32):
        ix=(mid*RATE).astype(int)
        if np.any(ix-half<0) or np.any(ix+half>=len(y)):return None
        return np.maximum((cum[ix+half]-cum[ix-half])/(2*half),1e-10)
    known=np.array([LEVEL_DB[c] for c in codes],float)
    best=None
    for d in np.arange(*period_bounds):
        for start in np.arange(*start_bounds):
            centers=start+(np.arange(len(codes))+.5)*d
            a=magnitudes(centers)
            if a is None:continue
            db=20*np.log10(a)
            xx=np.column_stack((np.ones(len(codes)),known,centers-centers.mean()))
            coef=np.linalg.lstsq(xx,db,rcond=None)[0]
            if not (.25<coef[1]<2.):continue
            resid=db-xx@coef
            err=np.mean(resid**2)
            if best is None or err<best[0]:
                best=(float(err),float(start),float(d),[float(v) for v in coef],db)
    if best is None:raise ValueError('no plausible envelope alignment')
    err,start,period,coef,db=best
    return {'start_s':start,'step_period_s':period,'fitted_gain_db_scale':coef[1],
            'rms_fit_error_db':float(np.sqrt(err)),'centers_s':list((start+(np.arange(len(codes))+.5)*period)),
            'observed_dbfs':db.tolist()}

def complex_plateau(y,fit,codes):
    t=np.arange(len(y))/RATE
    times=np.asarray(fit['centers_s'])
    period=fit['step_period_s']
    half=min(.003,period*.28)
    n=max(3,round(half*RATE))
    signal=[]
    for tc in times:
        k=round(tc*RATE);signal.append(np.mean(y[k-n:k+n]))
    signal=np.array(signal)
    ref_idx=np.flatnonzero(np.array(codes)==0x22)
    # Adjacent REG36 reference plateaus are separated ~24ms. Their
    # carrier phase rotates beyond +/-pi at ordinary K6 oscillator drift;
    # blindly np.unwrap() on high-reference means incorrectly selects a
    # +176deg branch instead of physical -184deg and creates false 180deg
    # AM-PM coupling. Disambiguate with local carrier frequency measured
    # INSIDE each high-level reference plateau.
    local_freq=[]
    for i in ref_idx:
        tc=times[i]
        k=round(tc*RATE)
        x=y[k-n:k+n]
        slope=np.polyfit(np.arange(len(x))/RATE,
                         np.unwrap(np.angle(x)),1)[0]/(2*np.pi)
        local_freq.append(float(slope))
    local_freq=np.array(local_freq)
    unwrapped_refs=np.empty(len(ref_idx),float)
    unwrapped_refs[0]=float(np.angle(signal[ref_idx[0]]))
    for z in range(1,len(ref_idx)):
        prev,cur=ref_idx[z-1],ref_idx[z]
        wrapped=np.angle(signal[cur]*np.conj(signal[prev]))
        dt=times[cur]-times[prev]
        expected=2*np.pi*(local_freq[z-1]+local_freq[z])/2*dt
        delta=wrapped+2*np.pi*round((expected-wrapped)/(2*np.pi))
        unwrapped_refs[z]=unwrapped_refs[z-1]+delta
    slope,offset=np.polyfit(times[ref_idx],unwrapped_refs,1)
    drift_phase=np.polyval([slope,offset],times[ref_idx])
    residual_ref=unwrapped_refs-drift_phase
    if np.max(np.abs(np.diff(residual_ref)))>np.pi:
        raise ValueError('reference unwrap inconsistent with local RF slopes')
    rows=[]
    for j,c in enumerate(codes):
        row={'index':j,'code':f'0x{c:02x}','time_s':float(times[j]),
             'dbfs':float(20*np.log10(max(abs(signal[j]),1e-12)))}
        if c!=0x22 and j>0 and j<len(codes)-1 and codes[j-1]==codes[j+1]==0x22:
            # Compare lower-code phasor to adjacent measured high-code references.
            lo,hi=unwrapped_refs[np.where(ref_idx==j-1)[0][0]],unwrapped_refs[np.where(ref_idx==j+1)[0][0]]
            fraction=(times[j]-times[j-1])/(times[j+1]-times[j-1])
            phase_ref=(1-fraction)*lo+fraction*hi
            db_lo=20*np.log10(max(abs(signal[j]),1e-12))
            db_hi=(20*np.log10(abs(signal[j-1]))+20*np.log10(abs(signal[j+1])))/2
            row.update({'relative_db':float(db_lo-db_hi),
                        'relative_phase_deg':float(np.degrees(np.angle(signal[j]*np.exp(-1j*phase_ref))))})
        rows.append(row)
    by_code={}
    for c in (0x1a,0x12,0x0a):
        sub=[r for r in rows if r['code']==f'0x{c:02x}' and 'relative_db' in r]
        by_code[f'0x{c:02x}']={'relative_db':mean_sd([r['relative_db'] for r in sub]),
                               'relative_phase_deg':mean_sd([r['relative_phase_deg'] for r in sub])}
    return {'carrier_reference_slope_hz':float(slope/(2*np.pi)),
            'reference_local_frequencies_hz':local_freq.tolist(),
            'per_stage':rows,'by_code':by_code}

def complex_transients(y,fit,codes):
    """Short-step complex gain relative to interpolated adjacent reference.

    The inferred time grid includes software SPI/poll overhead. A 2ms
    command dwell is NOT an independently measured 2ms RF settling step.
    """
    times=np.asarray(fit['centers_s'],float)
    n=max(3,min(round(fit['step_period_s']*.20*RATE),28))
    values=np.array([np.mean(y[round(t*RATE)-n:round(t*RATE)+n])
                     for t in times])
    rows=[]
    for i in range(2,len(codes)-1,2):
        assert codes[i-1]==codes[i+1]==0x22
        lc,rc=values[i-1],values[i+1]
        # Reference gaps ~5.5ms; carrier rotates less than a half-cycle at
        # measured ~25Hz. The reference pair does not need an ambiguous
        # 24ms phase unwrap, unlike the 10ms stage.
        phase0=np.angle(lc)
        dphi=np.angle(rc*np.conj(lc))
        frac=(times[i]-times[i-1])/(times[i+1]-times[i-1])
        phref=phase0+frac*dphi
        dbref=(1-frac)*db(abs(lc))+frac*db(abs(rc))
        rows.append({'index':i,'code':f'0x{codes[i]:02x}',
                     'relative_db':db(abs(values[i]))-dbref,
                     'relative_phase_deg':float(np.degrees(
                        np.angle(values[i]*np.exp(-1j*phref))))})
    by_code={}
    for c in (0x1a,0x12,0x0a):
        sub=[r for r in rows if r['code']==f'0x{c:02x}']
        by_code[f'0x{c:02x}']={
            'relative_db':mean_sd([r['relative_db'] for r in sub]),
            'relative_phase_deg':mean_sd([r['relative_phase_deg'] for r in sub])}
    return {'window_halfwidth_samples':n,'by_code':by_code,'per_stage':rows}

def analyze(z,original_gain_change_sample,fs=FS,version=2):
    if fs!=FS:raise ValueError('rate mismatch')
    if version!=2:
        raise ValueError('v1 capture has unsettled RTL gain and must not be used as complex-gain calibration')
    z=np.asarray(z,np.complex64)
    y=resample_poly(z*np.exp(2j*np.pi*281200*np.arange(len(z))/FS),1,FS//RATE)
    gain_s=original_gain_change_sample/FS
    # The native reference at low tuner gain ends before gain_s; clamp analysis
    # after the SDR amplifier has settled at 28dB.
    # The first physical capture changed tuner gain inside calibration
    # plateaus. V2 explicitly waits 150ms after PA-off so the SDR is
    # settled. Steady stage starts after the actual sample gain transition.
    s0=max(gain_s+.075,.62)
    stage1=align(y,PLATEAU,(s0,.80,.0005),(.0105,.01351,.00005))
    ph=complex_plateau(y,stage1,PLATEAU)
    end1=stage1['start_s']+len(PLATEAU)*stage1['step_period_s']
    dyn=DYNAMIC_V2
    stage2=align(y,dyn,(end1-.015,end1+.035,.0005),(.0022,.003251,.00005))
    dyn=complex_transients(y,stage2,dyn)
    return {'physical_data_only':True,'gain_change_s':gain_s,'stage1':stage1,
            'complex_gain':ph,'stage2':stage2,'complex_transient_gain':dyn,
            'limitations':['Timing inferred by known-waveform IQ amplitude crosscorrelation; no RFIC-edge measurement',
                           'Nearby reference interpolation assumes no nonlinear oscillator drift across 20ms',
                           'Relative SDR complex RF voltage, not calibrated output power',
                           'Only 3 repeats per gain, uncertainty is sample scatter not independent RF calibration']}

def main():
    p=argparse.ArgumentParser();p.add_argument('iq',type=Path);p.add_argument('result',type=Path)
    a=p.parse_args();r=json.loads(a.result.read_text())
    run=r['runs']['calibration']
    assert r['original_restored'] and run['module_result']['result']==88
    assert not run['capture_errors']
    d=analyze(np.fromfile(a.iq,np.complex64),run['gain_transition_sample'],version=2)
    print(json.dumps(d,indent=2))
if __name__=='__main__':main()
