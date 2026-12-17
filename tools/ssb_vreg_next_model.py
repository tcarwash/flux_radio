#!/usr/bin/env python3
"""Offline test of one newly measured 0x11 gain code in the existing polar model.

No inference about adjacent unmeasured codes or dynamic RF behavior.
"""
import json
from pathlib import Path
from ssb_polar_oversample_model import simulate
ROOT=Path(__file__).resolve().parents[1]
PHASE=ROOT/'tools/upstream_ssb/data/k6b_fskhold_coarse.json'
STEADY=ROOT/'docs/evidence/k6-ssb-complex-gain-v2-20261217.json'
MEASURED=ROOT/'docs/evidence/k6-ssb-fine-vreg-next-20261217.json'

def compare():
    fine=json.loads(MEASURED.read_text())
    assert fine['original_restored'] and fine['candidate']['slope_corrected_relative_db']<0
    db=float(fine['candidate']['slope_corrected_relative_db'])
    source=json.loads(STEADY.read_text())['steady_fit']['relative_gain_and_phase']
    known={'0x22':0.,'0x1a':source['0x1a']['relative_db']['mean'],
            '0x12':source['0x12']['relative_db']['mean'],
            '0x0a':source['0x0a']['relative_db']['mean']}
    allcodes={**known,'0x11':known['0x12']+db}
    phase=json.loads(PHASE.read_text())
    result={}
    for scale in (.55,.65,.75,.90,1.0):
        a=simulate(phase,{'amp_code_mean_db':known},2000,scale,(0x12,0x0a),0)
        b=simulate(phase,{'amp_code_mean_db':allcodes},2000,scale,(0x12,0x11,0x0a),0)
        result[str(scale)]={'two_code':{k:a[k] for k in ('gain_writes','duty_by_code','unwanted_300_dbc','usb_lsb_db')},
                            'with_0x11':{k:b[k] for k in ('gain_writes','duty_by_code','unwanted_300_dbc','usb_lsb_db')}}
    return {'codes_db_relative_0x22':allcodes,'scale_sweep':result,
            'limitations':['Ideal static gain model only, not physical polar RF',
                           'Single 0x11 pulse and different captures for 0x0A/0x12',
                           'No dynamic settling, AM-PM coupling or speech envelope tested',
                           'No other secondary VREG code is calibrated']}

if __name__=='__main__':
    print(json.dumps(compare(),indent=2))
