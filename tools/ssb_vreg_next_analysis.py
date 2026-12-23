#!/usr/bin/env python3
"""One-pulse SDR analysis of isolated FD6818B REG36 0x11 against flanking 0x12.

Guarded interior windows exclude RFIC transitions. Relative dB and phase only;
not a calibrated power measurement or a dynamic settling model.
"""
import argparse
import json
from pathlib import Path
import numpy as np
from ssb_vreg_single_analysis import downconvert,bin_signal

WINDOWS=((.730,.748),(.759,.777),(.788,.805))

def analyze(raw):
    time,db,phase=bin_signal(downconvert(raw),.700,.825)
    windows=[(time>=lo)&(time<hi) for lo,hi in WINDOWS]
    if any(m.sum()<12 for m in windows):raise ValueError('insufficient plateau samples')
    selected=np.logical_or.reduce(windows)
    centered=time[selected]-.770
    indicator=windows[1][selected].astype(float)
    x=np.column_stack((np.ones(sum(selected)),centered,indicator))
    beta=np.linalg.lstsq(x,db[selected],rcond=None)[0]
    residual=db[selected]-x@beta
    cov=np.linalg.inv(x.T@x)*(residual@residual)/(len(residual)-3)
    ref=windows[0]|windows[2]
    phasepoly=np.polyfit(time[ref]-.770,phase[ref],2)
    phasediff=phase[windows[1]]-np.polyval(phasepoly,time[windows[1]]-.770)
    means=[float(db[w].mean()) for w in windows]
    return {
       'code_reference':'0x12','code_candidate':'0x11',
       'plateau_windows_s':[list(w) for w in WINDOWS],
       'count_1ms_bins':[int(w.sum()) for w in windows],
       'plateau_dbfs':dict(zip(('before_0x12','candidate_0x11','after_0x12'),means)),
       'flanking_reference_relative_db':float(means[1]-(means[0]+means[2])/2),
       'slope_corrected_relative_db':float(beta[2]),
       'conditional_regression_se_db':float(np.sqrt(cov[2,2])),
       'residual_rms_db':float(np.sqrt(np.mean(residual**2))),
       'phase_deg_vs_quadratic_reference':float(np.degrees(phasediff.mean())),
       'phase_scatter_deg':float(np.degrees(phasediff.std())),
       'limitations':['Single pulse; no replicate uncertainty or code monotonicity',
           'Fixed windows selected after inspecting capture; standard error excludes window selection',
           'Native LO phase drift corrected by quadratic fit to local 0x12 references',
           'Does not characterize RF envelope transient or absolute radiated output power']
    }

def main():
    p=argparse.ArgumentParser();p.add_argument('iq',type=Path)
    p.add_argument('--result',type=Path);p.add_argument('--out',type=Path)
    args=p.parse_args()
    if args.result:
        r=json.loads(args.result.read_text())
        assert r['original_restored'] and r['runs']['vreg11']['module_result']['result']==90
        assert r['runs']['vreg11']['cleanup_verified'] and not r['runs']['vreg11']['capture_errors']
    z=np.fromfile(args.iq,np.complex64)
    content=json.dumps(analyze(z),indent=2)+'\n'
    if args.out:args.out.write_text(content)
    else:print(content)

if __name__=='__main__':main()
