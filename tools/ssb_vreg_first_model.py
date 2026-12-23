#!/usr/bin/env python3
"""Read-only sensitivity check: measured VREG 0x21 in existing polar envelope.

This is a static-gain *simulation* combining separately collected SDR RF gain
measurements. It does not infer unmeasured VREG codes or mean speech SSB works.
"""
import json,argparse
from pathlib import Path
from ssb_k6_twotone_seq import generate as gen_phase
from ssb_polar_oversample_model import simulate
from ssb_k6_polar_deep_seq import generate as gen_deep
import numpy as np
BASE=Path(__file__).resolve().parents[1]
FINE=BASE/'docs/evidence/k6-ssb-fine-vreg-first-20261217.json'
STEADY=BASE/'docs/evidence/k6-ssb-complex-gain-v2-20261217.json'
FSK=BASE/'tools/upstream_ssb/data/k6b_fskhold_coarse.json'

def merged():
    first=json.loads(FINE.read_text())
    steady=json.loads(STEADY.read_text())['steady_fit']['relative_gain_and_phase']
    fine=float(first['measurements']['relative_amplitude_db'])
    levels={'0x22':0.,
            '0x21':fine,
            '0x1a':steady['0x1a']['relative_db']['mean'],
            '0x12':steady['0x12']['relative_db']['mean'],
            '0x0a':steady['0x0a']['relative_db']['mean']}
    assert -2.0<fine<0.,'0x21 must be proven lower and relative to0x22'
    return {'amp_code_mean_db':levels,
        'type':'combined separate PA-off physical captures, static only',
        'unmeasured_codes_not_supported':True}

def compare():
    g=merged();f=json.loads(FSK.read_text())
    pairs=[('original_deep',.65,(0x12,0x0a)),
           ('fine_added_deep',.65,(0x22,0x21,0x1a,0x12,0x0a)),
           ('original_fullscale',1.0,(0x22,0x1a,0x12,0x0a)),
           ('fine_added_fullscale',1.0,(0x22,0x21,0x1a,0x12,0x0a))]
    output={}
    for label,scale,legal in pairs:
        v=simulate(f,g,2000,scale,legal,0)
        output[label]={k:v[k] for k in ('gain_rate_hz','scale','codes','gain_writes','duty_by_code',
                                        'wanted_1300_dbc','unwanted_300_dbc','usb_lsb_db')}
    return {'calibration_sources':{'fine':str(FINE),'existing_codes':str(STEADY),'fsk':str(FSK)},
            'model':'ideal instantaneous static RF envelope plus previously measured FSK phase; no time constant or AM-PM',
            'comparisons':output,
            'limitations':['Unmeasured code combinations intentionally not synthesized',
                           'No dynamic amplitude timing/settling or pulse quantization at 2000 updates/s',
                           'Merging captures at different tuner gains/frequency drift only valid for relative dB estimates',
                           'Cannot predict physical IMD or sideband floor from these simplified transfer functions']}
def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path)
    a=p.parse_args()
    out=json.dumps(compare(),indent=2)+'\n'
    if a.out:a.out.write_text(out)
    else:print(out)
if __name__=='__main__':main()
