#!/usr/bin/env python3
"""Offline measured 0x12/0x0A deeper PA-off envelope, adjusted reference scale."""
import argparse,json
from pathlib import Path
import numpy as np
from ssb_k6_twotone_seq import RATE,N,F1,F2,RATIO
SCALE=.65
LEGAL=(0x12,0x0a)
def generate(cal):
    levels={int(k,16):10**(float(v)/20) for k,v in cal['amp_code_mean_db'].items()}
    if not all(k in levels for k in LEGAL):raise ValueError('missing physically measured code')
    t=(np.arange(N)+.5)/RATE
    ideal=np.exp(2j*np.pi*F1*t)+RATIO*np.exp(2j*np.pi*F2*t)
    desired=SCALE*abs(ideal)/(1+RATIO)
    seq=np.array([min(LEGAL,key=lambda k:abs(levels[k]-v)) for v in desired],np.uint8)
    meta={'slots':N,'slot_rate':RATE,'scale':SCALE,
          'codes':[hex(k) for k in LEGAL],
          'level_amplitudes':{hex(k):levels[k] for k in LEGAL},
          'count':{hex(k):int((seq==k).sum()) for k in LEGAL},
          'transitions':int(sum(seq[1:]!=seq[:-1]))}
    return seq,meta
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cal',type=Path);p.add_argument('out',type=Path);a=p.parse_args()
    seq,meta=generate(json.loads(a.cal.read_text()))
    rows=',\n '.join(','.join(f'0x{v:02x}' for v in seq[i:i+20]) for i in range(0,N,20))
    a.out.write_text('/* Measured PA-off 0x12/0x0A, relative scale .65. */\n'
                     'static const uint8_t ss_amp[SS_N]={\n '+rows+'\n};\n')
    print(json.dumps(meta,indent=2))
if __name__=='__main__':main()
