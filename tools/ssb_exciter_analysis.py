#!/usr/bin/env python3
"""Coherent relative carrier measurements for the fixed PA-off gain ladder."""
import argparse,json
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly

CODES=['22','1a','12','0a','02','0a','12','1a','22']

def analyze(z,fs,coarse,reference,windows,noise_windows):
    rate=32000
    if fs%rate or len(windows)!=len(CODES):raise ValueError('invalid sampling or stage count')
    y=resample_poly(z*np.exp(-2j*np.pi*coarse*np.arange(len(z))/fs),1,fs//rate)
    def cut(a,b):
        if not 0<=a<b<=len(y)/rate:raise ValueError('bad window')
        return y[round(a*rate):round(b*rate)]
    q=cut(*reference)
    ref=np.polyfit(np.arange(len(q))/rate,np.unwrap(np.angle(q)),1)[0]/(2*np.pi)
    y*=np.exp(-2j*np.pi*ref*np.arange(len(y))/rate)
    db=lambda x:float(20*np.log10(max(abs(x),1e-15)))
    n=round((windows[0][1]-windows[0][0])*rate)
    assert all(abs((b-a)*rate-n)<1e-6 for a,b in windows)
    noise=np.array([abs(y[i:i+n].mean()) for a,b in noise_windows for i in range(round(a*rate),round(b*rate)-n+1,n)])
    if len(noise)<10:raise ValueError('insufficient off-air noise windows')
    threshold=float(np.quantile(noise,.95))
    pa=abs(cut(*reference).mean())
    rows=[]
    for code,(a,b) in zip(CODES,windows):
        q=cut(a,b);amp=abs(q.mean())
        rows.append(dict(code=code,window_s=[a,b],amplitude_dbfs=db(amp),
                         detected=bool(amp>threshold*2),margin_over_noise_p95_db=db(amp/threshold),
                         phase_rad=float(np.angle(q.mean())) if amp>threshold*2 else None))
    baseline=np.mean([10**(x['amplitude_dbfs']/20) for x in [rows[0],rows[-1]]])
    for x in rows:
        x['relative_to_22_db']=x['amplitude_dbfs']-db(baseline) if x['detected'] else None
    return dict(native_reference_baseband_hz=float(coarse+ref),reference_window_s=reference,
                pa_on_dbfs=db(pa),baseline_22_dbfs=db(baseline),pa_off_relative_db=db(baseline/pa),
                noise_p95_dbfs=db(threshold),noise_windows=len(noise),
                conservative_detection_limit_dbfs=db(threshold*2),rows=rows,
                detection_limit_relative_db=db(threshold*2/baseline),
                method='fixed native-reference coherent averages, manual settled stage windows inferred from IQ; signal below 6 dB above off-air p95 is not quantified; phase refers to global native carrier and includes drift; no calibrated absolute RF power')

def main():
    p=argparse.ArgumentParser();p.add_argument('iq',type=Path);p.add_argument('windows',type=Path);a=p.parse_args()
    w=json.loads(a.windows.read_text())
    print(json.dumps(analyze(np.fromfile(a.iq,np.complex64),1024000,w['coarse_hz'],w['reference'],w['stages'],w['noise']),indent=2))
if __name__=='__main__':main()
