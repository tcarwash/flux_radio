#!/usr/bin/env python3
"""Only two measured gain levels; 2k/s fixed-length lab polar amplitude header.

This is an OFFLINE quantizer. Fixed RF gain is not equal to ideal calibrated
envelope; no physical simultaneous polar transmission has been tested.
"""
import argparse,json
from pathlib import Path
import numpy as np
from ssb_k6_twotone_seq import RATE,N,F1,F2,RATIO

def generate(cal):
    levels={int(k,16):10**(float(v)/20) for k,v in cal['amp_code_mean_db'].items()}
    legal=[0x1a,0x12]
    for k in legal:
        if k not in levels:raise ValueError('missing measured gain code')
    t=(np.arange(N)+.5)/RATE
    z=np.exp(2j*np.pi*F1*t)+RATIO*np.exp(2j*np.pi*F2*t)
    env=abs(z)/(1+RATIO)
    seq=np.array([min(legal,key=lambda k:abs(levels[k]-v)) for v in env],dtype=np.uint8)
    changes=int(np.count_nonzero(seq[1:]!=seq[:-1]))
    return seq,dict(slots=N,slot_rate=RATE,codes=[hex(k) for k in legal],
                    level_amplitudes={hex(k):levels[k] for k in legal},
                    count={hex(k):int((seq==k).sum()) for k in legal},transitions=changes,
                    max_unquantized_error=float(max(abs(env-np.array([levels[k] for k in seq])))),
                    ideal_input_peak_to_trough_db=float(20*np.log10((1+RATIO)/(1-RATIO))))
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cal',type=Path);p.add_argument('out',type=Path)
    a=p.parse_args();seq,meta=generate(json.loads(a.cal.read_text()))
    lines=',\n '.join(','.join(f'0x{v:02x}' for v in seq[i:i+20]) for i in range(0,N,20))
    a.out.write_text('/* Calibrated only at coarse PA-off gain codes 0x1A/0x12. */\n'
                     'static const uint8_t ss_amp[SS_N]={\n '+lines+'\n};\n')
    print(json.dumps(meta,indent=2))
if __name__=='__main__':main()
