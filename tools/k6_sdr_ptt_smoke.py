#!/usr/bin/env python3
"""Single bounded VHF carrier/RTL-SDR capture for Flux live PTT acceptance.
NO MICIN/TX-filter modification; not a 4-FSK test.
Bench assumption: the K6 has the same antenna load as the documented Nov19
antenna-to-antenna SDR trials. Radio power/SWR cannot be verified by software.
Exactly one PTT lease, 150ms; no retries. Requires --one-shot-ptt
and explicit --confirm-antenna-load for any FUTURE rerun.
"""
import argparse
import json
import threading
import time
from pathlib import Path

import numpy as np
import serial

from k6_live import LiveLink
from k6_sdr_rx_baseline import capture, analyze

CENTER=146_560_000
PERMITTED_DURATION=0.15

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--one-shot-ptt",action="store_true",required=True)
    parser.add_argument("--confirm-antenna-load",action="store_true",required=True,
                        help="operator has verified a suitable antenna or 50-ohm RF load")
    parser.add_argument("--out-dir",type=Path,required=True)
    a=parser.parse_args()
    a.out_dir.mkdir(parents=True,exist_ok=True)
    stem=a.out_dir/"rtl-single-ptt-146560000"
    if any(stem.with_suffix(x).exists() for x in (".npy",".json")):
        raise SystemExit("capture exists; no repeat attempts")
    before=json.loads((a.out_dir/"rtl-baseline-146560000.json").read_text())
    if before["peak_rel_noise_db"]>12 or before["adc_clip_frac"]>0:
        raise SystemExit("channel occupied or SDR clipped; TX prohibited")
    out={}
    with serial.Serial("/dev/ttyUSB0",115200,timeout=.05) as port:
        link=LiveLink(port,timeout=2.5)
        caps=link.capabilities()
        s=link.status()
        active=s["vfos"][s["master"]]
        if not ("ptt" in caps["features"] and s["standby_idle"] and
                not s["transmitting"] and not s["squelch_open"] and
                not s["sleeping"] and s["battery_volts"]>=7.0 and
                active["hz"]==CENTER and active["mode"]=="FM"):
            raise SystemExit(f"preflight refused: {s} {caps}")
        ready=threading.Event()
        def record():
            ready.set()
            try:
                data,fs=capture(CENTER,4.5,0)
                out["iq"]=(data,fs)
            except Exception as e:out["error"]=str(e)
        t=threading.Thread(target=record,daemon=False)
        t.start()
        try:
            if not ready.wait(1):
                raise RuntimeError("SDR thread failed to start")
            time.sleep(1.0)
            if out.get("error") or not t.is_alive():
                raise RuntimeError("SDR not running")
            # The live PTT API keys through a one-time 800ms lease and
            # always attempts de-key in finally, even on failure.
            after=link.ptt_burst(PERMITTED_DURATION)
        finally:
            t.join()
        if "error" in out or "iq" not in out:
            raise RuntimeError(f"SDR failed: {out.get('error')}")
        if after["transmitting"] or not after["standby_idle"]:
            raise RuntimeError("radio not confirmed in RX; stop")
    data,fs=out["iq"]
    np.save(stem.with_suffix(".npy"),data)
    z=(data[::2].astype(np.float32)-127.5)+1j*(data[1::2].astype(np.float32)-127.5)
    n=8192
    fft=np.fft.fftshift(np.fft.fft(z[:len(z)//n*n].reshape(-1,n)*np.hanning(n),axis=1),axes=1)
    p=np.abs(fft)**2
    f=np.fft.fftshift(np.fft.fftfreq(n,1/fs))
    mask=(abs(f)>1000)&(abs(f)<80000)
    near=p[:,mask].max(axis=1)
    noise=float(np.median(near[:30]))
    strength=10*np.log10(np.maximum(near,1e-8)/max(noise,1e-8))
    peak_idx=int(np.argmax(strength))
    idx=np.argmax(p[peak_idx,mask])
    result={"center_hz":CENTER,"duration_requested_s":PERMITTED_DURATION,
            "radio_before":s,"radio_after":after,"transmitted":True,
            "micin_enabled":False,"modulation":"unmodulated FM carrier (smoke test only)",
            "sdr_sample_rate":fs,"sdr_samples":len(z),
            "peak_elevation_over_baseline_db":round(float(np.max(strength)),2),
            "peak_offset_hz":round(float(f[mask][idx])),
            "peak_elapsed_s":round((peak_idx+0.5)*n/fs,3),
            "near_carrier_adc_clip_fraction":round(float(np.mean((data<=1)|(data>=254))),6)}
    stem.with_suffix(".json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))
if __name__=="__main__": main()
