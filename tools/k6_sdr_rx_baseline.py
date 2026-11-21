#!/usr/bin/env python3
"""RX-only RTL2832U baseline spectrum recorder. NO RADIO TX OR SERIAL.
Provides a reliable, gain-locked tuner baseline before any experimental
Flux MICIN signal capture. Uses librtlsdr and avoids Soapy SDR dependencies.
"""
import argparse
import ctypes as C
import json
import os
from pathlib import Path
import sys
import time
import numpy as np

def capture(center_hz, seconds=2, gain_tenths_db=0):
    fs=1024000
    lib=C.CDLL("librtlsdr.so.0")
    def bind(name, atypes):
        f=getattr(lib,"rtlsdr_"+name)
        f.argtypes=atypes
        f.restype=C.c_int
        return f
    op=bind("open",[C.POINTER(C.c_void_p),C.c_uint32])
    freq=bind("set_center_freq",[C.c_void_p,C.c_uint32])
    rate=bind("set_sample_rate",[C.c_void_p,C.c_uint32])
    gm=bind("set_tuner_gain_mode",[C.c_void_p,C.c_int])
    gain=bind("set_tuner_gain",[C.c_void_p,C.c_int])
    reset=bind("reset_buffer",[C.c_void_p])
    read=bind("read_sync",[C.c_void_p,C.c_void_p,C.c_int,C.POINTER(C.c_int)])
    close=bind("close",[C.c_void_p])
    p=C.c_void_p()
    if op(C.byref(p),0)!=0:raise RuntimeError("SDR unavailable")
    try:
        for f,args in [(freq,(p,int(center_hz))),(rate,(p,fs)),
                       (gm,(p,1)),(gain,(p,int(gain_tenths_db))),
                       (reset,(p,))]:
            err=f(*args)
            if err!=0:raise RuntimeError(f"{f.__name__} failed: {err}")
        nbytes=int(seconds*fs)*2
        chunks=[]
        got=C.c_int()
        buf=C.create_string_buffer(262144)
        for _ in range((nbytes+len(buf)-1)//len(buf)):
            if read(p,buf,len(buf),C.byref(got))!=0:
                raise RuntimeError("RTL short/failed read")
            if got.value%2 or got.value==0:raise RuntimeError("invalid I/Q buffer")
            chunks.append(np.frombuffer(buf.raw[:got.value],dtype=np.uint8).copy())
        return np.concatenate(chunks)[:nbytes],fs
    finally:
        close(p)

def analyze(x,fs):
    z=(x[0::2].astype("f")-127.5)+1j*(x[1::2].astype("f")-127.5)
    n=8192
    blocks=z[:len(z)//n*n].reshape(-1,n)
    fft=np.fft.fftshift(np.fft.fft(blocks*np.hanning(n),axis=1),axes=1)
    p=np.mean(abs(fft)**2,axis=0)
    f=np.fft.fftshift(np.fft.fftfreq(n,1/fs))
    mask=(abs(f)>2500)&(abs(f)<40000)
    within=np.max(p[mask])
    noise=np.median(p[(abs(f)>70000)&(abs(f)<300000)])
    return {"peak_rel_noise_db":round(float(10*np.log10(within/noise)),2),
            "baseline_rms":round(float(np.std(z)),2),
            "adc_clip_frac":round(float(np.mean((x<=1)|(x>=254))),6),
            "peak_offset_hz":round(float(f[mask][np.argmax(p[mask])]))}

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--freq",type=int,default=146560000)
    a.add_argument("--seconds",type=float,default=2)
    a.add_argument("--gain-db",type=float,default=0.0)
    a.add_argument("--out-dir",type=Path,required=True)
    a=a.parse_args()
    if a.seconds<.25 or a.seconds>6:raise SystemExit("seconds must be .25-6")
    a.out_dir.mkdir(parents=True,exist_ok=True)
    if not 0 <= a.gain_db <= 45:
        raise SystemExit("gain must be 0..45 dB")
    stem=a.out_dir/f"rtl-baseline-{a.freq}-g{int(a.gain_db*10)}"
    if stem.with_suffix(".json").exists():raise SystemExit("refusing to overwrite baseline")
    x,fs=capture(a.freq,a.seconds,round(a.gain_db*10))
    info={"center_hz":a.freq,"sample_rate":fs,"capture_seconds":a.seconds,
          "gain_db_requested":a.gain_db,
          "receive_only":True,"iq_samples":len(x)//2,**analyze(x,fs)}
    np.save(stem.with_suffix(".npy"),x)
    stem.with_suffix(".json").write_text(json.dumps(info,indent=2)+"\n")
    print(json.dumps(info,indent=2))
if __name__=="__main__":main()
