#!/usr/bin/env python3
"""TX-16D read-only CTCSS gate phase-memory discriminator.

The 100-Hz REG_07 source is constant while REG_51[15] gates its FM output.
One PA-on emission with four unequal OFF gaps. Test:
  A free-running internal 100-Hz clock through gate=0
  B oscillator frozen while gate=0
  C oscillator reset to a repeatable phase at each gate=1

ONLY ON0+ON1 supply shared effective tone frequency and phase anchor.
ON2..ON4 held out. Receiver is raw complex RF IQ converted to
FM-discriminator audio; no direct RF-IQ waveform controllability claim.
All waveform times, margins and thresholds are frozen BEFORE physical TX.
No hardware imports or write calls.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.optimize import minimize_scalar

from k6_tx_tone_rf_analyze import demod_raw,FS_PROC
from k6_tx16a_subaudio_rf_analyze import FIRST_S,LAST_S,detect_pa_rise

WORD=2064
NOMINAL_HZ=100.0
INTRO_S=.210
ON_S=.167
OFF_S=(.057,.073,.089,.111)
END_S=.120
MARGIN_S=.017
MAX_RATE_ERR_HZ=3.0
MIN_AUDIO_DEVIATION_HZ=120.0
MIN_ON_OFF_RATIO=5.0
MIN_MODEL_GAP_DEG=25.0
MAX_MODEL_RMS_DEG=30.0

def windows(onset):
    on=[(onset,onset+INTRO_S)]
    off=[]
    t=onset+INTRO_S
    for gap in OFF_S:
        off.append((t,t+gap));t+=gap
        on.append((t,t+ON_S));t+=ON_S
    off.append((t,t+END_S))
    return on,off

def circular_delta(radians):
    return float(np.angle(np.exp(1j*radians)))

def rms_deg(angles):
    v=np.rad2deg(np.asarray(angles,float))
    return float(np.sqrt(np.mean(v*v)))

def fit_tone(f,t,a,b,hz):
    trim=min(MARGIN_S,(b-a)*.22)
    keep=(t>=a+trim)&(t<b-trim)
    if int(keep.sum())<2000: raise ValueError("too few samples in CTCSS phase window")
    tau=t[keep]-t[0]
    yy=np.asarray(f[keep],float)
    trig=np.stack((np.sin(2*np.pi*hz*tau),np.cos(2*np.pi*hz*tau),
                   np.ones(len(tau))),axis=1)
    fit=np.linalg.lstsq(trig,yy,rcond=None)[0]
    residual=yy-trig@fit
    return dict(
        deviation_hz=float(np.hypot(fit[0],fit[1])),
        global_phase_rad=float(np.arctan2(fit[1],fit[0])),
        fit_rms_hz=float(np.sqrt(np.mean(residual*residual))),
        dc_hz=float(fit[2]),
        n_samples=int(keep.sum()),
    )

def fit_pilot_rate(f,t,on):
    # Fixed frequency band (no heldout input and no changing emission timing).
    lo=NOMINAL_HZ-MAX_RATE_ERR_HZ;hi=NOMINAL_HZ+MAX_RATE_ERR_HZ
    def objective(hz):
        values=[fit_tone(f,t,a,b,hz) for a,b in on[:2]]
        return sum(v["fit_rms_hz"]**2*v["n_samples"] for v in values)
    result=minimize_scalar(objective,bounds=(lo,hi),method="bounded",
                           options={"xatol":.00002})
    if not result.success or not lo<result.x<hi:
        raise ValueError("pilot-only CTCSS frequency could not be fitted")
    return float(result.x)

def evaluate_phase(f,t,onset):
    on,off=windows(onset)
    if on[-1][1]>t[-1] or on[0][0]<t[0]:
        raise ValueError("CTCSS gate waveform outside observed RF")
    hz=fit_pilot_rate(f,t,on)
    on_values=[fit_tone(f,t,a,b,hz) for a,b in on]
    off_values=[]
    for a,b in off:
        keep=(t>=a+MARGIN_S)&(t<b-MARGIN_S)
        if int(keep.sum())<800:raise ValueError("too few OFF samples")
        v=f[keep]
        off_values.append(dict(
            ac_rms_hz=float(np.std(v)),dc_frequency_hz=float(np.mean(v)),
            n_samples=int(keep.sum()),
        ))
    onamp=float(np.median([v["deviation_hz"] for v in on_values]))
    off_rms=float(np.median([v["ac_rms_hz"] for v in off_values]))
    if onamp<MIN_AUDIO_DEVIATION_HZ or onamp<off_rms*MIN_ON_OFF_RATIO:
        raise ValueError("insufficient CTCSS ON/OFF amplitude separation")
    anchor=on_values[1]["global_phase_rad"]
    anchor_start=on[1][0]
    models={}
    for model in ("free_running","frozen_during_off","reset_on_enable"):
        residuals=[]
        predictions=[]
        for i in (2,3,4):
            if model=="free_running":
                phi=anchor
            elif model=="frozen_during_off":
                phi=anchor-2*np.pi*hz*sum(OFF_S[1:i])
            else:
                phi=anchor-2*np.pi*hz*(on[i][0]-anchor_start)
            predictions.append(float(np.rad2deg(circular_delta(phi))))
            residuals.append(circular_delta(on_values[i]["global_phase_rad"]-phi))
        models[model]=dict(
            heldout_phase_rms_deg=rms_deg(residuals),
            residuals_heldout_deg=[float(np.rad2deg(v)) for v in residuals],
            predicted_phases_deg=predictions,
            heldout_indexes=[2,3,4],
        )
    rank=sorted(models,key=lambda x:models[x]["heldout_phase_rms_deg"])
    best=models[rank[0]]["heldout_phase_rms_deg"]
    runner=models[rank[1]]["heldout_phase_rms_deg"]
    passed=bool(best<=MAX_MODEL_RMS_DEG and runner-best>=MIN_MODEL_GAP_DEG)
    return dict(
        programmed_frequency_word=WORD,nominal_subaudio_hz=NOMINAL_HZ,
        pilot_fitted_subaudio_hz=hz,frequency_and_phase_from_first_two_ON_only=True,
        holdout_ON_indexes=[2,3,4],
        on_windows=[dict(start_s=float(a),end_s=float(b),**v)
                    for (a,b),v in zip(on,on_values)],
        off_windows=[dict(start_s=float(a),end_s=float(b),**v)
                     for (a,b),v in zip(off,off_values)],
        on_median_deviation_hz=onamp,off_median_ac_rms_hz=off_rms,
        on_off_ratio=onamp/max(off_rms,1e-9),
        candidate_models=models,
        selected_phase_model=rank[0] if passed else "undetermined",
        qualified_model_separation=passed,
        model_rms_runner_gap_deg=float(runner-best),
        limit_model_max_rms_deg=MAX_MODEL_RMS_DEG,
        limit_model_min_rms_gap_deg=MIN_MODEL_GAP_DEG,
        receiver_audio_phase_not_absolute_rf_phase=True,
    )

def analyze_file(path:Path):
    f,amp=demod_raw(path,early_s=FIRST_S,late_s=LAST_S)
    detect=detect_pa_rise(amp)
    t=FIRST_S+np.arange(len(f))/FS_PROC
    result=evaluate_phase(f,t,detect["pa_rise_s"])
    with path.open("rb") as fd:
        digest=hashlib.file_digest(fd,"sha256").hexdigest()
    return dict(
        study="Flux K6 B-chip TX16D independent CTCSS phase-gating",
        raw_iq=str(path),raw_iq_sha256=digest,offline_read_only=True,
        normal_voice_oscillator_REG70_71_not_used=True,
        source_reg07_word_held_constant=True,
        physical_FM_discriminator_audio_phase_only=True,
        direct_RF_complex_IQ_phase_DAC_demonstrated=False,
        rf=detect,gate_phase=result,
    )

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--iq",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    arg=p.parse_args(argv)
    if arg.out.exists():p.error("refusing to overwrite report")
    report=analyze_file(arg.iq)
    arg.out.parent.mkdir(parents=True,exist_ok=True)
    arg.out.write_text(json.dumps(report,indent=2)+"\n")
    s=report["gate_phase"]
    print("CTCSS pilot Hz",round(s["pilot_fitted_subaudio_hz"],5),
          "ON deviation",round(s["on_median_deviation_hz"],1),
          "OFF rms",round(s["off_median_ac_rms_hz"],1))
    print("phase models",{
        k:round(v["heldout_phase_rms_deg"],2)
        for k,v in s["candidate_models"].items()
    }, "selected",s["selected_phase_model"])
    print("saved",arg.out)

if __name__=="__main__":
    main()
