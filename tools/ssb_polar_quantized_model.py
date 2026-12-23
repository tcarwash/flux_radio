#!/usr/bin/env python3
"""Offline only: compare measured four-code coarse PA-off envelope to ideal SSB."""
import argparse,json
from collections import Counter
from pathlib import Path
import numpy as np
from ssb_k6_twotone_seq import generate,RATE,N,DIAL,F1,F2,RATIO,mf
from ssb_twotone_analysis import spectrum

def polar_models(phase_cal,amplitude_cal):
    seq,meta=generate(phase_cal)
    g,h=mf.gain_table(phase_cal)
    rate=32000;up=rate//RATE
    hz=np.interp(seq,g,h)-DIAL
    t=np.arange(N*up)/rate
    phase=np.r_[0,np.cumsum(np.repeat(hz,up)[:-1])]*2*np.pi/rate
    z=np.exp(1j*phase)
    ideal=np.exp(2j*np.pi*F1*t)+RATIO*np.exp(2j*np.pi*F2*t)
    env=abs(ideal)/abs(ideal).max()
    slot_envelope=abs(np.exp(2j*np.pi*F1*((np.arange(N)+.5)/RATE))+
                      RATIO*np.exp(2j*np.pi*F2*((np.arange(N)+.5)/RATE)))/(1+RATIO)
    amp=amplitude_cal['amp_code_mean_db']
    codes=tuple(amp)
    levels=np.array([10**(amp[c]/20) for c in codes])
    nearest=np.argmin(abs(slot_envelope[:,None]-levels[None,:]),axis=1)
    e_nearest=np.repeat(levels[nearest],up)
    # Time-domain first-order error feedback (ideal instantaneous amplitude,
    # not validated hardware transfer or drive dynamics).
    quantized=[];err=0.
    for want in slot_envelope:
        k=int(np.argmin(abs(levels-(want+err))))
        quantized.append(k)
        err=float(np.clip(err+want-levels[k],-.5,.5))
    e_dither=np.repeat(levels[quantized],up)
    # Hypothetical interpolation at gain-code spacing 2, NOT measured or permitted
    # by the installed guard; only helps decide whether further calibration is useful.
    known=sorted((int(c,16),float(db)) for c,db in amp.items())
    steps=np.arange(0x0A,0x23,2)
    fine_db=np.interp(steps,[c for c,_ in known],[v for _,v in known])
    fine_levels=10**(fine_db/20)
    e_fine=np.repeat(fine_levels[np.argmin(abs(slot_envelope[:,None]-fine_levels[None,:]),axis=1)],up)
    return {
     'scope':'offline simulations only, no RF characterization of polar or unmeasured codes',
     'measured_amp_mean_db':amp,'two_tone':meta,
     'required_envelope_range_db':float(20*np.log10(env.max()/env.min())),
     'available_codes':list(codes),
     'nearest_counts':dict(Counter(codes[i] for i in nearest)),
     'dither_counts':dict(Counter(codes[i] for i in quantized)),
     'ideal_linear':spectrum(ideal,rate),
     'phase_only':spectrum(z,rate),
     'ideal_envelope_with_phase_tracker':spectrum(z*env,rate),
     'coarse_nearest_code':spectrum(z*e_nearest,rate),
     'coarse_error_diffusion':spectrum(z*e_dither,rate),
     'hypothetical_interpolated_codes_02step':spectrum(z*e_fine,rate),
     'hypothetical_code_levels_db':{hex(int(c)):float(db) for c,db in zip(steps,fine_db)}
    }

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('phase_cal',type=Path);p.add_argument('amp_cal',type=Path);a=p.parse_args()
    print(json.dumps(polar_models(json.loads(a.phase_cal.read_text()),json.loads(a.amp_cal.read_text())),indent=2))
if __name__=='__main__':main()
