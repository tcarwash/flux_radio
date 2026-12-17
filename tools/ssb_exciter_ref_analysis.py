#!/usr/bin/env python3
"""Analyze 17-stage interleaved PA-off gain sequence versus adjacent 0x22 refs.

Timing is inferred from amplitude pattern, NOT read from RF register edges.
Amplitude/phase estimates are relative RF IQ, not absolute calibrated RF power.
"""
from pathlib import Path
import argparse,json
import numpy as np
from scipy.signal import resample_poly

CODES=[0x22,0x1a,0x22,0x12,0x22,0x0a,0x22,0x02,0x22,
       0x02,0x22,0x0a,0x22,0x12,0x22,0x1a,0x22]
RATE=32000
def db(a):return float(20*np.log10(max(float(a),1e-15)))
def unwrap_delta_with_expected_frequency(wrapped_delta,expected_cycles):
    """Unwrap a reference-reference phase delta using local frequency slopes."""
    return float(wrapped_delta+2*np.pi*np.round(expected_cycles-wrapped_delta/(2*np.pi)))

def analyze(z,fs,gain_change_sample):
    if fs!=1024000:raise ValueError('unexpected sample rate')
    if not len(z)>=fs:raise ValueError('truncated RF capture')
    # RF reference is around -281200 Hz in this specific recording.
    coarse=-281200.0
    y=resample_poly(z*np.exp(-2j*np.pi*coarse*np.arange(len(z))/fs),1,fs//RATE)
    gain_change_s=gain_change_sample/fs
    n=round(.010*RATE)
    def window(center):
        j=int(center*RATE)
        if not n<=j<len(y)-n:return None
        return y[j-n//2:j+n//2].mean()
    # Infer only the common initial time and the uniform slot duration.
    candidates=[]
    for start in np.arange(.519,.541,.001):
        for period in np.arange(.019,.02401,.0002):
            times=start+(np.arange(17)+.5)*period
            if times[0]<=gain_change_s+.012 or times[-1]>.900:continue
            c=np.array([window(x) for x in times])
            a=np.array([db(abs(x)) for x in c])
            refs=a[np.array(CODES)==0x22]
            lows=a[np.array(CODES)!=0x22]
            # All refs should be strong and stable, lows should be lower.
            score=float(refs.mean()-lows.mean()-.25*refs.std()-.3*max(0,-42-refs.min()))
            candidates.append((score,start,period,times,c,a))
    if not candidates:raise ValueError('could not align stages')
    score,start,period,times,coh,amp=max(candidates,key=lambda x:x[0])
    ref_indices=[i for i,c in enumerate(CODES) if c==0x22]
    ref_amplitudes=amp[ref_indices].tolist()
    # Reference carrier may drift beyond +/-half-cycle between 42.8ms
    # reference slots. Use the frequency slope measured WITHIN each reference
    # plateau to disambiguate wrap; otherwise one 0x12 phase looks ~180 deg.
    ref_freq={}
    for i in ref_indices:
        j=round(times[i]*RATE)
        q=y[j-n//2:j+n//2]
        local_t=np.arange(len(q))/RATE
        ref_freq[i]=float(np.polyfit(local_t,np.unwrap(np.angle(q)),1)[0]/(2*np.pi))
    result=[]
    for i,(code,t,a,c) in enumerate(zip(CODES,times,amp,coh)):
        row=dict(index=i,code=f'0x{code:02X}',time_s=round(float(t),6),dbfs=float(a))
        if code!=0x22:
            left,right=i-1,i+1
            rel=float(a-(amp[left]+amp[right])/2)
            fraction=float((t-times[left])/(times[right]-times[left]))
            wrapped=np.angle(coh[right]*np.conj(coh[left]))
            expected_cycles=(ref_freq[left]+ref_freq[right])/2*(times[right]-times[left])
            delta=unwrap_delta_with_expected_frequency(wrapped,expected_cycles)
            phase_interp=np.angle(coh[left])+fraction*delta
            phase_err=np.angle(coh[i]*np.exp(-1j*phase_interp))
            row.update(relative_to_adjacent_refs_db=rel,
                       phase_to_adjacent_refs_deg=float(np.rad2deg(phase_err)))
        result.append(row)
    # Off-air at high gain, same 10ms coherent integration, fixed frequency.
    noise=np.array([abs(window(x)) for x in np.arange(.915,min(len(y)/RATE-.011,1.275),.011)])
    p95=float(np.quantile(noise,.95))
    th=2*p95 # conservative 6 dB above measured off-air P95
    for row in result:
        row['reliable']=bool(row['dbfs']>=db(th))
        if not row['reliable']:
            row['relative_to_adjacent_refs_db']=None
            row['phase_to_adjacent_refs_deg']=None
    by_code={}
    for code in (0x1a,0x12,0x0a,0x02):
        rows=[r for r in result if r['code']==f'0x{code:02X}']
        by_code[f'0x{code:02X}']=dict(
            relative_db=[r['relative_to_adjacent_refs_db'] for r in rows],
            phase_deg=[r['phase_to_adjacent_refs_deg'] for r in rows],
            reliable=[r['reliable'] for r in rows])
    return dict(
        sample_rate=fs,iq_samples=len(z),rf_baseband_coarse_hz=coarse,
        gain_transition_s=gain_change_s,
        timing_source='posthoc IQ sequence correlation, no hardware register edge timestamps',
        fit=dict(initial_slot_s=float(start),period_s=float(period),reference_vs_low_score_db=float(score)),
        noise_p95_dbfs=db(p95),minimum_reliable_dbfs=db(th),
        reference_dbfs=dict(mean=float(np.mean(ref_amplitudes)),min=float(np.min(ref_amplitudes)),
                            max=float(np.max(ref_amplitudes)),sd=float(np.std(ref_amplitudes))),
        reference_frequency_slopes_hz={str(i):v for i,v in ref_freq.items()},
        stages=result,by_code=by_code,
        interpretation='Positive amplitude range proven only for 0x0A vs 0x22; very-low 0x02 below reliable detection. Phase estimates are relative to linear interpolation of neighboring refs and can be biased by LO drift. No absolute RF power/spectral compliance.'
    )

def main():
    p=argparse.ArgumentParser();p.add_argument('iq',type=Path);p.add_argument('result',type=Path);a=p.parse_args()
    r=json.loads(a.result.read_text());data=analyze(np.fromfile(a.iq,np.complex64),r['fs'],r['gain_transition_sample'])
    print(json.dumps(data,indent=2))
if __name__=='__main__':main()
