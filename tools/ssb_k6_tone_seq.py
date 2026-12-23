#!/usr/bin/env python3
"""Generate a bounded, calibrated K6B single-tone phase sequence offline."""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent / 'upstream_ssb'))
import mini_fmssb as mf

def generate(cal, rate=2000, tone=1000, dial=600, slots=200):
    if rate != 2000 or slots != 200 or tone != 1000 or dial != 600:
        raise ValueError("only the reviewed short bench tone is supported")
    g,h=mf.gain_table(cal)
    ph=2*np.pi*tone*np.arange(slots+1)/rate
    seq=mf.track_phase(ph,np.zeros(slots,bool),rate,dial,g,h)
    hz=np.interp(seq,g,h)-dial
    err=np.angle(np.exp(1j*(np.r_[0,np.cumsum(2*np.pi*hz/rate)]-ph)))
    return seq, dict(rate=rate,tone_hz=tone,dial_hz=dial,slots=slots,
                     mean_hz=float(hz.mean()),phase_rms_rad=float(np.sqrt(np.mean(err**2))),
                     gains=sorted(set(map(int,seq))))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cal',type=Path);p.add_argument('out',type=Path)
    a=p.parse_args()
    seq,d=generate(json.loads(a.cal.read_text()))
    rows=',\n '.join(','.join(map(str,seq[i:i+20])) for i in range(0,len(seq),20))
    a.out.write_text('/* Generated from measured K6B coarse calibration; no runtime control. */\n'
                     '#define SS_N 200u\n#define SS_SLOT_TICKS 5u\n'
                     'static const uint8_t ss_seq[SS_N]={\n '+rows+'\n};\n')
    print(json.dumps(d))
if __name__=='__main__':main()
