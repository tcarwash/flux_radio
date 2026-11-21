#!/usr/bin/env python3
"""One 70cm FM transmit/SDR capture on an existing Flux K6 radio.
Strictly a single 150-ms leased PTT; no firmware flash, no custom modulation,
no automatic retries. Tunes the active VFO from 146.560 to 433.500 MHz, then
restores it. RF reception uses RTL-SDR at 433.750 MHz to avoid zero IF.
Requires the operator to accept that the antenna/load cannot be remotely
inspected. Never use this as evidence of legal occupied bandwidth or RF power.
"""
import argparse
import json
import threading
import time
from pathlib import Path

import numpy as np
import serial

from k6_live import LiveLink
from k6_sdr_rx_baseline import capture

TX_HZ=433_500_000
SDR_HZ=433_750_000
PREDICTED_OFFSET=-280_375
RF_HOLD_S=.15
SDR_SECONDS=4.5


def baseline_clear(iq):
    fs=1_024_000; n=8192
    x=(iq[0::2].astype(np.float32)-127.5)+1j*(iq[1::2].astype(np.float32)-127.5)
    t=x[:len(x)//n*n].reshape(-1,n)
    power=np.mean(np.abs(np.fft.fftshift(np.fft.fft(t*np.hanning(n),axis=1),axes=1))**2,axis=0)
    f=np.fft.fftshift(np.fft.fftfreq(n,d=1/fs))
    near=abs(f-PREDICTED_OFFSET)<15_000
    flank=(abs(f-PREDICTED_OFFSET)>40_000)&(abs(f-PREDICTED_OFFSET)<65_000)
    ratio=10*np.log10(power[near].max()/np.median(power[flank]))
    return float(ratio)


def burst_analysis(raw,fs):
    z=(raw[0::2].astype(np.float32)-127.5)+1j*(raw[1::2].astype(np.float32)-127.5)
    n=8192
    m=z[:len(z)//n*n].reshape(-1,n)
    p=np.abs(np.fft.fftshift(np.fft.fft(m*np.hanning(n),axis=1),axes=1))**2
    f=np.fft.fftshift(np.fft.fftfreq(n,d=1/fs))
    search=(f>-325000)&(f<-235000)
    peaks=p[:,search].max(axis=1)
    ref=float(np.median(peaks[:20]))
    rise=10*np.log10(np.maximum(peaks,1e-20)/max(ref,1e-20))
    strongest=int(np.argmax(rise))
    freq=float(f[search][np.argmax(p[strongest,search])])
    band=abs(f-freq)<7500
    powers=p[:,band].sum(axis=1)
    ref2=float(np.median(powers[:20]))
    gain=10*np.log10(np.maximum(powers,1e-20)/max(ref2,1e-20))
    active=np.where(gain>10)[0]
    # Separate runs to avoid joining isolated noise spikes with an RF burst.
    segments=[]
    if len(active):
        start=prev=int(active[0])
        for i in active[1:]:
            i=int(i)
            if i>prev+1:
                if prev-start>=2: segments.append((start,prev))
                start=i
            prev=i
        if prev-start>=2: segments.append((start,prev))
    segs=[{"start_s":round(s*n/fs,3),"end_s":round((e+1)*n/fs,3),
           "duration_s":round((e-s+1)*n/fs,3),
           "max_rel_power_db":round(float(gain[s:e+1].max()),2)}
          for s,e in segments]
    return {"carrier_offset_from_sdr_hz":freq,
            "observed_rf_frequency_hz":round(SDR_HZ+freq),
            "peak_bin_rise_db":round(float(rise.max()),2),
            "band_power_rise_db":round(float(gain.max()),2),
            "sdr_adc_clip_fraction":float(np.mean((raw<=1)|(raw>=254))),
            "segments":segs,
            "detected_rf_burst":bool(segs) and bool(gain.max()>15)}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--one-short-test",action="store_true",required=True)
    ap.add_argument("--ack-antenna-not-remotely-verified",action="store_true",required=True)
    ap.add_argument("--out-dir",type=Path,required=True)
    args=ap.parse_args()
    args.out_dir.mkdir(parents=True,exist_ok=True)
    stem=args.out_dir/"rtl-single-ptt-433500000"
    if any(stem.with_suffix(x).exists() for x in (".npy",".json")):
        raise SystemExit("Existing capture detected. No automatic second TX.")
    baseline_path=args.out_dir/"rtl-baseline-433750000-g0.npy"
    if not baseline_path.exists(): raise SystemExit("Must make receive-only baseline first")
    base=np.load(baseline_path,allow_pickle=False,mmap_mode="r")
    peak=baseline_clear(base)
    if peak>12:
        raise SystemExit(f"TX REFUSED: SDR near 433.47MHz has +{peak:.1f}dB activity")
    out={}
    report={"attempts":1,"source":"Flux 70cm legacy normal FM PTT",
            "target_hz":TX_HZ,"sdr_hz":SDR_HZ,
            "ptt_lease_duration_s":RF_HOLD_S,"baseline_peak_db":round(peak,2),
            "known_vfo_a_power":"High (read-only SPI backup decoding)",
            "antenna_and_swr_measured":False,
            "experimental_micin_enabled":False,
            "tail_elimination_enabled_on_radio":True}
    initial_hz=None
    error=None
    with serial.Serial("/dev/ttyUSB0",115200,timeout=.05) as port:
        link=LiveLink(port,timeout=2.5)
        old=link.status()
        original=old["vfos"][old["master"]]
        initial_hz=original["hz"]
        if not (old["standby_idle"] and not old["transmitting"] and
                not old["squelch_open"] and not old["sleeping"] and
                old["battery_volts"]>=7.0 and not original["memory"] and
                original["mode"]=="FM" and initial_hz==146_560_000 and
                "ptt" in link.capabilities()["features"]):
            raise RuntimeError(f"preflight refused: {old}")
        report["radio_before"]=old
        t=None
        try:
            now=link.tune(TX_HZ)
            assert now["vfos"][now["master"]]["hz"]==TX_HZ
            assert not now["transmitting"]
            if now["squelch_open"] or now["rssi_dbm"]>-85:
                raise RuntimeError(f"70cm channel appears active: {now}")
            report["radio_70cm_before_tx"]=now
            ready=threading.Event()
            def record():
                ready.set()
                try:out["iq"]=capture(SDR_HZ,SDR_SECONDS,0)
                except Exception as e:out["sdr_error"]=str(e)
            t=threading.Thread(target=record,daemon=False)
            t.start()
            if not ready.wait(1):raise RuntimeError("SDR did not start")
            time.sleep(.65)
            if out.get("sdr_error") or not t.is_alive():raise RuntimeError("SDR did not start recording")
            report["radio_after_ptt"]=link.ptt_burst(RF_HOLD_S)
        except Exception as exc:
            error=repr(exc)
        finally:
            # This path always runs, including aborted or failed transmit.
            if t is not None:t.join()
            try:
                if link.status()["transmitting"]:
                    raise RuntimeError("TX remains active - DO NOT REPEAT")
                if initial_hz is not None:
                    restored=link.tune(initial_hz)
                    report["radio_restored"]=restored
                    if restored["transmitting"] or restored["vfos"][restored["master"]]["hz"]!=initial_hz:
                        raise RuntimeError("Could not confirm RX/VFO restoration")
            except Exception as ex:
                error=(error or "")+"; restore: "+repr(ex)
    if out.get("sdr_error"):error=(error or "")+"; SDR: "+out["sdr_error"]
    if "iq" in out:
        raw,fs=out["iq"]
        np.save(stem.with_suffix(".npy"),raw)
        report["iq_samples"]=len(raw)//2
        report["analysis"]=burst_analysis(raw,fs)
    if error:report["error"]=error
    stem.with_suffix(".json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
    if error:raise SystemExit("Experiment aborted; see saved trace")
if __name__=="__main__":main()
