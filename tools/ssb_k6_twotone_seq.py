#!/usr/bin/env python3
"""Generate fixed unequal two-tone phase-only test, based on measured K6B data."""
import argparse,json
from pathlib import Path
import numpy as np
from ssb_k6_tone_seq import mf

RATE=2000
N=200
DIAL=600
F1,F2=800,1300
RATIO=.35

def generate(cal):
    t=np.arange(N+1)/RATE
    ideal=np.exp(2j*np.pi*F1*t)+RATIO*np.exp(2j*np.pi*F2*t)
    ph=np.unwrap(np.angle(ideal))
    g,h=mf.gain_table(cal)
    seq=mf.track_phase(ph,np.zeros(N,bool),RATE,DIAL,g,h)
    hz=np.interp(seq,g,h)-DIAL
    err=np.angle(np.exp(1j*(np.r_[ph[0],ph[0]+np.cumsum(2*np.pi*hz/RATE)]-ph)))
    return seq,dict(rate=RATE,slots=N,dial_hz=DIAL,tones_hz=[F1,F2],input_amplitude_ratio=RATIO,
                    phase_rms_rad=float(np.sqrt(np.mean(err**2))),gains=sorted(set(map(int,seq))))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cal',type=Path);p.add_argument('out',type=Path)
    a=p.parse_args()
    seq,d=generate(json.loads(a.cal.read_text()))
    rows=',\n '.join(','.join(map(str,seq[i:i+20])) for i in range(0,len(seq),20))
    a.out.write_text('/* Generated K6B unequal two-tone phase sequence. */\n'
                     '#define SS_N 200u\n#define SS_SLOT_TICKS 5u\n'
                     'static const uint8_t ss_seq[SS_N]={\n '+rows+'\n};\n')
    print(json.dumps(d))
if __name__=='__main__':main()
