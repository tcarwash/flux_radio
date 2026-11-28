#!/usr/bin/env python3
"""Offline, known-training analysis of Flux 300/600-symbol/s FSK-PDM SDR captures.

Uses only the first 16 known 8-level symbols for sample-time and frequency
scale/intercept fitting. Held-out symbol choices are never used in alignment.
Complex phase/IQ comparisons are trained on the same known first 16 symbols,
then evaluated separately on the withheld tail. NO RADIO I/O.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.ndimage import uniform_filter1d

FS=1_024_000
R=128_000
LO_SHIFT_HZ=280_500
TRAIN=16
RF_AMP_THRESHOLD=2.1


def _recover_iq(raw:np.ndarray,fs:int=FS)->tuple[np.ndarray,float]:
    if raw.dtype!=np.uint8 or raw.ndim!=1 or len(raw)<2*fs:
        raise ValueError("need captured interleaved unsigned U8 I/Q")
    start_s=.68
    stop_s=min(1.45,len(raw)/2/fs)
    a=int(start_s*fs);b=int(stop_s*fs)
    part=raw[2*a:2*b]
    x=(part[::2].astype(np.float32)-127.5)+1j*(part[1::2].astype(np.float32)-127.5)
    t=np.arange(len(x))/fs+a/fs
    x*=np.exp(2j*np.pi*LO_SHIFT_HZ*t)
    # Polyphase complex anti-alias reconstruction (not a calibrated channel filter).
    y=signal.resample_poly(x,1,8,window=("kaiser",10))
    return y,a/fs


def _active_interval(y:np.ndarray)->tuple[int,int]:
    rms=uniform_filter1d(np.abs(y),size=128)
    hot=rms>RF_AMP_THRESHOLD
    edges=np.diff(np.pad(hot.astype(int),(1,1)))
    spans=[(int(a),int(b)) for a,b in zip(np.where(edges==1)[0],
                                          np.where(edges==-1)[0]) if b-a>int(.14*R)]
    if not spans:
        raise ValueError("no bounded RF activity detected")
    a,b=max(spans,key=lambda pair:pair[1]-pair[0])
    if not .14<(b-a)/R<.75:
        raise ValueError("unexpected RF duration")
    return a,b


def _complex_scores(y:np.ndarray,start_s:float,t0:float,targets:np.ndarray,
                    chips:str,symbol_baud:int,measured_deviation_hz:float,
                    lowpass_hz:float=1600.)->dict:
    """Phase/CFO training on known first 16 symbols only; score held-out tail."""
    dur=len(targets)/symbol_baud
    i0=int(round((t0-start_s)*R))
    i1=int(round((t0+dur-start_s)*R))
    actual=y[i0:i1].copy()
    if len(actual)<int(dur*R)-4:
        raise ValueError("IQ data ended before target symbols")
    times=np.arange(len(actual))/R
    indices=np.clip(np.floor(times*symbol_baud).astype(int),0,len(targets)-1)
    desired_hz=targets[indices]
    chip_array=np.fromiter((int(c) for c in chips),dtype=np.uint8)
    ci=np.clip(np.floor(times*4800).astype(int),0,len(chip_array)-1)
    native_hz=measured_deviation_hz*(2*chip_array[ci].astype(float)-1)
    sos=signal.butter(5,lowpass_hz,btype="lowpass",fs=R,output="sos")
    got=signal.sosfiltfilt(sos,actual)
    cutoff=TRAIN/symbol_baud
    train=(times>=1/symbol_baud)&(times<cutoff-.5/symbol_baud)
    tail=(times>=(TRAIN+1)/symbol_baud)&(times<dur-1/symbol_baud)
    if not train.any() or not tail.any():
        raise ValueError("insufficient training or held-out IQ samples")
    results={}
    for name,freq_hz in (("target_8fsk",desired_hz),("ideal_native_2fsk",native_hz)):
        ref=signal.sosfiltfilt(sos,np.exp(2j*np.pi*np.cumsum(freq_hz)/R))
        ratio=got*np.conj(ref)
        residual=np.unwrap(np.angle(ratio))
        # The initial phase and residual carrier frequency are inferred
        # ONLY from the known training portion; heldout is untouched.
        slope,phase0=np.polyfit(times[train],residual[train],1)
        compensated=got*np.exp(-1j*(slope*times+phase0))
        scalar=np.vdot(ref[train],compensated[train])/np.vdot(ref[train],ref[train])
        matched=scalar*ref[tail]
        measured=compensated[tail]
        normalizer=max(float(np.vdot(matched,matched).real),1e-12)
        coherence=abs(np.vdot(matched,measured))/np.sqrt(
            normalizer*max(float(np.vdot(measured,measured).real),1e-12))
        evm=np.sqrt(float(np.vdot(measured-matched,measured-matched).real)/normalizer)
        results[name]={
            "estimated_carrier_residual_hz_from_training":round(float(slope/(2*np.pi)),2),
            "heldout_complex_coherence":round(float(coherence),5),
            "heldout_trainfit_normalized_evm":round(float(evm),5),
            "training_iq_samples":int(train.sum()),
            "heldout_iq_samples":int(tail.sum()),
            "comparison_lowpass_hz":lowpass_hz
        }
    return results


def _train_native_phase_alignment(y:np.ndarray,start_s:float,estimate_t0:float,
                                  chips:str,symbol_baud:int,deviation_hz:float)->tuple[float,float]:
    """Choose native-chip timing ONLY by first TRAIN known symbols, never tail."""
    chip_array=np.fromiter((int(c) for c in chips),dtype=np.uint8)
    n=int(round(TRAIN*R/symbol_baud))
    t=np.arange(n)/R
    ci=np.clip(np.floor(t*4800).astype(int),0,len(chip_array)-1)
    ideal=deviation_hz*(2*chip_array[ci].astype(float)-1)
    sos=signal.butter(5,1600,fs=R,output="sos")
    ref=signal.sosfiltfilt(sos,np.exp(2j*np.pi*np.cumsum(ideal)/R))
    train=(t>=1/symbol_baud)&(t<(TRAIN-.5)/symbol_baud)
    et=float(np.vdot(ref[train],ref[train]).real)
    best=(-1.,None)
    for delta in np.arange(-.00125,.0012501,.000025):
        t0=estimate_t0+delta
        i=int(round((t0-start_s)*R))
        if i<0 or i+n>len(y):
            continue
        obs=signal.sosfiltfilt(sos,y[i:i+n])
        phase_res=np.unwrap(np.angle(obs*np.conj(ref)))
        slope,phase0=np.polyfit(t[train],phase_res[train],1)
        aligned=obs*np.exp(-1j*(slope*t+phase0))
        coherence=float(abs(np.vdot(ref[train],aligned[train]))/
                        np.sqrt(et*max(float(np.vdot(aligned[train],aligned[train]).real),1e-12)))
        if coherence>best[0]:
            best=(coherence,t0)
    if best[1] is None:
        raise ValueError("no native-FSK phase-training timing candidate")
    return float(best[1]),float(best[0])


def analyze(raw:np.ndarray,manifest:dict,*,fs=FS)->dict:
    symbols=np.array(manifest["symbols"],dtype=np.int32)
    symbol_baud=int(manifest["symbol_baud"])
    if symbol_baud not in (300,600) or not 16<len(symbols)<=88 or len(set(symbols)&set(range(8)))<7:
        raise ValueError("invalid 8-FSK manifest or symbol rate")
    if int(manifest["native_baud"])!=4800 or int(manifest["native_fsk_gain_code"])!=21:
        raise ValueError("expected hardware-calibrated 4800-baud gain-21 vector")
    expected_chip_count=(4800//symbol_baud)*len(symbols)
    chips=manifest["pdm_chip_bits"]
    if len(chips)!=expected_chip_count or set(chips)-{"0","1"}:
        raise ValueError("bad PDM chip truth")
    targets=(symbols.astype(float)-3.5)*300.
    y,start_s=_recover_iq(raw,fs)
    begin,end=_active_interval(y)
    burst_start=start_s+begin/R
    burst_end=start_s+end/R
    f=np.angle(y[1:]*np.conj(y[:-1]))*R/(2*np.pi)
    filtered=signal.sosfiltfilt(signal.butter(4,max(750,symbol_baud*2.5),
                                             fs=R,output="sos"),f)
    dur=1/symbol_baud
    # Burst overhead measured from real FSK packets, not part of FIFO truth.
    # Constrain with the preceding known 320-chip pilot and the RF end time.
    # For 300/600 symbol rates, pilot duration is identical (320/4800 s).
    span_end=burst_end-len(symbols)*dur
    lo=burst_start+.083
    hi=min(burst_start+.101,span_end+.0003)
    if hi<=lo:
        raise ValueError("burst too short for 44/88 symbols")
    best=None
    for t0 in np.arange(lo,hi,.00005):
        values=[]
        for j in range(len(symbols)):
            left=t0+(j+.25)*dur
            right=t0+(j+.75)*dur
            k=int((left-start_s)*R);l=int((right-start_s)*R)
            if k<0 or l>len(filtered) or l<=k:
                values=[];break
            values.append(float(np.mean(filtered[k:l])))
        if len(values)!=len(symbols):
            continue
        obs=np.array(values)
        tr=targets[:TRAIN];got=obs[:TRAIN]
        slope=float(np.cov(got,tr)[0,1]/np.var(tr))
        offset=float(np.mean(got)-slope*np.mean(tr))
        if not 0.55<=slope<=1.5:
            continue
        residual=float(np.sqrt(np.mean((got-(offset+slope*tr))**2)))
        if best is None or residual<best[0]:
            best=(residual,float(t0),slope,offset,obs)
    if best is None:
        raise ValueError("cannot acquire known training sequence")
    training_rms,t0,slope,offset,obs=best
    normalized=(obs-offset)/slope
    levels=(np.arange(8)-3.5)*300.
    decoded=np.argmin(np.abs(normalized[:,None]-levels[None,:]),axis=1)
    report={
        "project":"Flux",
        "mode":"known-training 8-FSK frequency-DAC RF test",
        "native_baud":4800,
        "symbol_baud":symbol_baud,
        "training_symbols":TRAIN,
        "heldout_symbols":len(symbols)-TRAIN,
        "burst_start_s":round(burst_start,6),
        "burst_end_s":round(burst_end,6),
        "data_start_s_from_training":round(t0,6),
        "training_time_search_limited_to_known_pilot":True,
        "frequency_affine_slope_training_only":round(slope,6),
        "frequency_offset_hz_training_only":round(offset,3),
        "training_fit_rms_hz":round(training_rms,3),
        "training_symbol_errors":int(np.count_nonzero(decoded[:TRAIN]!=symbols[:TRAIN])),
        "heldout_symbol_errors":int(np.count_nonzero(decoded[TRAIN:]!=symbols[TRAIN:])),
        "heldout_correct_symbols":int(np.count_nonzero(decoded[TRAIN:]==symbols[TRAIN:])),
        "heldout_frequency_rmse_hz":round(float(np.sqrt(np.mean((normalized[TRAIN:]-targets[TRAIN:])**2))),3),
        "heldout_frequency_mae_hz":round(float(np.mean(np.abs(normalized[TRAIN:]-targets[TRAIN:]))),3),
        "heldout_frequency_correlation":round(float(np.corrcoef(obs[TRAIN:],targets[TRAIN:])[0,1]),6),
        "decoded_symbols":decoded.tolist(),
        "truth_symbols":symbols.tolist(),
        "recovered_symbol_offsets_hz":np.round(normalized,2).tolist(),
        "symbol_error_indices":[int(i) for i in np.flatnonzero(decoded!=symbols)],
        "method":"training-only time/gain/intercept fit, nearest-tone heldout score",
        "unbiased_blind_packet_decoder":False,
        "independent_evm_calibration":False,
        "calibrated_absolute_rf_level":False,
    }
    native_t0,training_coherence=_train_native_phase_alignment(
        y,start_s,t0,chips,symbol_baud,
        float(manifest["deviation_hz_hypothesis_from_gain21_iq"]))
    report["phase_training_alignment_time_s"]=round(native_t0,6)
    report["phase_alignment_relative_to_frequency_fit_us"]=round((native_t0-t0)*1e6,2)
    report["phase_alignment_training_native_coherence"]=round(training_coherence,6)
    report["complex_phase_models"]=_complex_scores(
        y,start_s,native_t0,targets,chips,symbol_baud,
        float(manifest["deviation_hz_hypothesis_from_gain21_iq"]))
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--iq",type=Path,required=True)
    p.add_argument("--manifest",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args(argv)
    if a.out.exists():
        p.error("refusing existing output overwrite")
    raw=np.load(a.iq,mmap_mode="r",allow_pickle=False)
    m=json.loads(a.manifest.read_text())
    row=analyze(raw,m)
    with a.iq.open("rb") as f:
        row["raw_npy_sha256"]=hashlib.file_digest(f,"sha256").hexdigest()
    row["raw_iq_path"]=str(a.iq)
    row["manifest_path"]=str(a.manifest)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(row,indent=2)+"\n")
    print(json.dumps({k:v for k,v in row.items()
                      if k not in ("decoded_symbols","truth_symbols",
                                   "recovered_symbol_offsets_hz")},indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
