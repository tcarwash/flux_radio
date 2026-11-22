#!/usr/bin/env python3
"""Receive-only bounded RTL-SDR APRS RF capture for the TH-D74 bench.

Waits for a strong 144.390 MHz burst while tuned 250 kHz high to avoid
the zero-IF/DC spur. Saves ~0.8 s before and ~2.8 s after the trigger.
No serial control, radio settings, PTT, writes or RF transmission.
"""
import argparse
from collections import deque
import ctypes as C
from datetime import datetime,timezone
import json
from pathlib import Path
import time

import numpy as np

FS=1024000
CHUNK=131072
CENTER_HZ=144640000
TARGET_HZ=144390000
# Lab working assumption: the K6/TH-D74 are on frequency, the RTL-SDR
# reports the same RF about 10 kHz low in its raw baseband spectrum.
# This corrects DETECTION ONLY; the commanded tuner and saved IQ stay raw.
# It is an empirical constant for this setup, not oscillator calibration.
DEFAULT_SDR_OFFSET_HZ=-10000
PRE_CHUNKS=6
POST_CHUNKS=22


def channel_energy_db(x,fs=FS,target_offset=TARGET_HZ-CENTER_HZ+DEFAULT_SDR_OFFSET_HZ):
    """Target-channel-to-adjacent-channel energy; not calibrated RSSI."""
    r=x.astype(np.float32).reshape(-1,2)
    z=(r[:,0]-127.5)+1j*(r[:,1]-127.5)
    n=8192
    windows=z[:len(z)//n*n].reshape(-1,n)
    f=np.fft.fftfreq(n,1/fs)
    mag=np.abs(np.fft.fft(windows*np.hanning(n),axis=1))**2
    mean=np.mean(mag,axis=0)
    target=np.abs(f-target_offset)<10000
    reference=(np.abs(f-target_offset)>30000)&(np.abs(f-target_offset)<90000)
    # Adjacent-bin excess alone can be fooled by a huge off-channel tone
    # and quantization/leakage in an otherwise noise-free signal. Require
    # substantial *total channel power fraction* as well. Normalizing the
    # integrated target energy by its share of Nyquist bandwidth makes
    # this ~0 dB on white noise and <=17 dB on an ideal in-channel tone.
    local_db=10*np.log10(max(np.mean(mean[target]),1e-10)/
                         max(np.median(mean[reference]),1e-10))
    target_fraction=float(np.sum(mean[target])/max(np.sum(mean),1e-12))
    expected_fraction=float(np.count_nonzero(target)/len(mean))
    concentration_db=10*np.log10(max(target_fraction,1e-15)/expected_fraction)
    return float(min(local_db,concentration_db))


def nearest_tuner_gain(available_tenths, requested_db):
    """Choose a *supported* RTL-SDR tuner gain in 0.1 dB units."""
    if not available_tenths or not 0<=requested_db<=35:
        raise ValueError("Requested gain must be 0..35 dB and tuner gains available")
    return min(available_tenths,key=lambda g:abs(g-requested_db*10))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out-dir",type=Path,required=True)
    p.add_argument("--timeout",type=float,default=150)
    p.add_argument("--threshold-db",type=float,default=8)
    p.add_argument("--trace",action="store_true",help="print peak relative RF energy every 2 s while waiting")
    p.add_argument("--gain-db",type=float,default=0.0,
                   help="Manual RTL-SDR tuner gain, 0..35 dB (default 0; do not overload near TH-D74)")
    p.add_argument("--sdr-offset-hz",type=int,default=DEFAULT_SDR_OFFSET_HZ,
                   help="Assumed raw SDR baseband error in Hz (default -10000; 0 disables compensation)")
    args=p.parse_args()
    if not 1<=args.timeout<=180 or not 6<=args.threshold_db<=45 or not 0<=args.gain_db<=35 or abs(args.sdr_offset_hz)>30000:
        p.error("timeout 1..180 s, threshold 6..45 dB, gain 0..35 dB, SDR offset within +/-30000 Hz")
    args.out_dir.mkdir(parents=True,exist_ok=True)
    out=args.out_dir/"th-d74-144390-rf.npy"
    meta=args.out_dir/"th-d74-144390-rf.json"
    if out.exists() or meta.exists():
        p.error("refusing to overwrite prior IQ capture")
    dll=C.CDLL("librtlsdr.so.0")
    def fn(name,types):
        f=getattr(dll,"rtlsdr_"+name)
        f.argtypes=types
        f.restype=C.c_int
        return f
    op=fn("open",[C.POINTER(C.c_void_p),C.c_uint32])
    tune=fn("set_center_freq",[C.c_void_p,C.c_uint32])
    sr=fn("set_sample_rate",[C.c_void_p,C.c_uint32])
    mode=fn("set_tuner_gain_mode",[C.c_void_p,C.c_int])
    gain=fn("set_tuner_gain",[C.c_void_p,C.c_int])
    gains=fn("get_tuner_gains",[C.c_void_p,C.POINTER(C.c_int)])
    reset=fn("reset_buffer",[C.c_void_p])
    read=fn("read_sync",[C.c_void_p,C.c_void_p,C.c_int,C.POINTER(C.c_int)])
    close=fn("close",[C.c_void_p])
    device=C.c_void_p()
    if op(C.byref(device),0):
        raise RuntimeError("RTL-SDR unavailable or busy")
    try:
        count=gains(device,None)
        if count<=0 or count>256:
            raise RuntimeError(f"RTL-SDR tuner gains unavailable ({count})")
        values=(C.c_int*count)()
        reported=gains(device,values)
        if reported<=0:
            raise RuntimeError("RTL-SDR failed to enumerate tuner gains")
        selected=nearest_tuner_gain(list(values)[:min(count,reported)],args.gain_db)
        for f,argv in ((tune,(device,CENTER_HZ)),(sr,(device,FS)),
                       (mode,(device,1)),(gain,(device,selected)),(reset,(device,))):
            err=f(*argv)
            if err:raise RuntimeError(f"{f.__name__} returned {err}")
        observed_offset=TARGET_HZ-CENTER_HZ+args.sdr_offset_hz
        print(f"ARMED RTL-SDR: monitor {TARGET_HZ/1e6:.3f} MHz, centered "
              f"{CENTER_HZ/1e6:.3f} MHz, gain {selected/10:.1f} dB "
              f"(requested {args.gain_db:.1f} dB), assumed SDR offset "
              f"{args.sdr_offset_hz:+d} Hz, detect at {observed_offset:+d} Hz "
              f"baseband. Send TH-D74 BCN.",flush=True)
        buf=C.create_string_buffer(CHUNK*2)
        got=C.c_int()
        ring=deque(maxlen=PRE_CHUNKS)
        recorded=None
        measured=[]
        trig=None
        deadline=time.monotonic()+args.timeout
        next_trace=time.monotonic()+2
        max_db=-100.0
        while time.monotonic()<deadline:
            if read(device,buf,len(buf),C.byref(got)):
                raise RuntimeError("RTL-SDR synchronous read failed")
            if got.value!=len(buf):
                raise RuntimeError(f"Short SDR read {got.value}")
            iq=np.frombuffer(buf.raw,dtype=np.uint8).copy()
            power=channel_energy_db(iq,target_offset=observed_offset)
            max_db=max(max_db,power)
            if args.trace and time.monotonic()>=next_trace:
                print(f"Waiting: highest APRS-channel concentration {max_db:.1f} dB "
                      f"(trigger {args.threshold_db:.1f} dB)",flush=True)
                next_trace=time.monotonic()+2
            if recorded is None:
                ring.append(iq)
                if power >= args.threshold_db:
                    recorded=list(ring)
                    trig=dict(monotonic=time.monotonic(),db=round(power,1))
                    measured=[power]
                    print(f"RF BURST detected: target-band relative energy "
                          f"{power:.1f} dB",flush=True)
            else:
                recorded.append(iq)
                measured.append(power)
                if len(recorded)>=len(ring)+POST_CHUNKS:
                    break
        if recorded is None:
            raise TimeoutError("No RF burst above threshold; no IQ file written")
        array=np.concatenate(recorded)
        clip=float(np.mean((array<=1)|(array>=254)))
        np.save(out,array)
        result=dict(center_hz=CENTER_HZ,aprs_hz=TARGET_HZ,sample_rate_hz=FS,
                    iq_samples=len(array)//2,seconds=len(array)/2/FS,
                    relative_trigger_db=trig["db"],
                    adc_clip_fraction=round(clip,6),
                    measured_relative_energy_max_db=round(float(max(measured)),1),
                    gain_db_requested=args.gain_db,
                    gain_db_applied=selected/10,
                    sdr_offset_hz_assumed=args.sdr_offset_hz,
                    expected_observed_offset_hz=observed_offset,
                    receive_only=True,
                    captured_at_utc=datetime.now(timezone.utc).isoformat(),
                    notes="Uncalibrated full RF IQ only, not AX.25 decode or attributed to any callsign")
        meta.write_text(json.dumps(result,indent=2)+"\n")
        print(json.dumps(result,indent=2),flush=True)
    finally:
        close(device)


if __name__=="__main__":
    main()
