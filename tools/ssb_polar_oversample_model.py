#!/usr/bin/env python3
"""Offline candidate envelope-update cadence model; NOT a hardware test."""
from pathlib import Path
import argparse,json
import numpy as np
from ssb_k6_twotone_seq import generate,RATE,N,DIAL,F1,F2,RATIO,mf
from ssb_twotone_analysis import spectrum
SAMPLE_RATE=32000

def simulate(freq_cal,gain_cal,rate,scale=.65,legal=(0x12,0x0a),tau_us=0,lead_us=0):
    if SAMPLE_RATE%rate or rate not in (2000,4000,8000):
        raise ValueError('unsupported envelope cadence')
    seq,_=generate(freq_cal)
    g,h=mf.gain_table(freq_cal)
    phase_freq=np.interp(seq,g,h)-DIAL
    phase_up=SAMPLE_RATE//RATE
    z=np.exp(2j*np.pi*np.r_[0,np.cumsum(np.repeat(phase_freq,phase_up)[:-1])]/SAMPLE_RATE)
    levels={int(code,16):10**(float(db)/20) for code,db in gain_cal['amp_code_mean_db'].items()}
    if not all(k in levels for k in legal):raise ValueError('gain code not measured')
    slots=N*rate//RATE
    ts=(np.arange(slots)+.5)/rate
    ideal=np.exp(2j*np.pi*F1*ts)+RATIO*np.exp(2j*np.pi*F2*ts)
    env=scale*abs(ideal)/(1+RATIO)
    codes=np.array(legal)[np.argmin(abs(env[:,None]-np.array([levels[k] for k in legal])[None,:]),axis=1)]
    gain=np.repeat(np.array([levels[k] for k in codes]),SAMPLE_RATE//rate)
    if lead_us:
        gain=np.roll(gain,-round(lead_us*SAMPLE_RATE/1e6))
    if tau_us:
        tau=tau_us*SAMPLE_RATE/1e6
        alpha=1-np.exp(-1/tau)
        filt=np.empty_like(gain)
        last=gain[0]
        for i,v in enumerate(gain):
            last=alpha*v+(1-alpha)*last
            filt[i]=last
        gain=filt
    spec=spectrum(z*gain,SAMPLE_RATE)
    return {'gain_rate_hz':rate,'scale':scale,'codes':[hex(k) for k in legal],
            'tau_us':tau_us,'lead_us':lead_us,'gain_writes':int(np.count_nonzero(codes[1:]!=codes[:-1])),
            'duty_by_code':{hex(k):int((codes==k).sum()) for k in legal},
            'wanted_1300_dbc':spec['tones']['1300']['dbc'],
            'unwanted_300_dbc':spec['tones']['300']['dbc'],
            'usb_lsb_db':spec['usb_lsb_db'],
            'spectrum':spec}

def main():
    p=argparse.ArgumentParser();p.add_argument('phase_cal',type=Path);p.add_argument('gain_cal',type=Path)
    a=p.parse_args()
    f=json.loads(a.phase_cal.read_text());g=json.loads(a.gain_cal.read_text())
    rows=[simulate(f,g,rate,scale,legal,tau) for rate in (2000,4000,8000)
          for scale,legal in ((.65,(0x12,0x0a)),(.9,(0x1a,0x12,0x0a)))
          for tau in (0,100,200)]
    print(json.dumps(rows,indent=2))
if __name__=='__main__':main()
