#!/usr/bin/env python3
"""Capture a 58-ms PA11 PCM slice on the next squelch-open event.

Receive-only K6/FD6818B laboratory test for a user-controlled TH-D74
Bell 202/APRS beacon. Requires a live-serial cable-only RAM host image.
Never keys TX, retunes, flashes firmware/SPI, or drives physical GPIO
outside the RAM module's existing reversible PA11 receive sampler.

Default mode captures a 58-ms tone probe. --full-packet selects a
separate RAM-only ~0.9-s 8-bit PA11 monitor capture for AX.25 decoding.
Frames are reported ONLY when CRC-valid, not inferred from tone energy.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from types import SimpleNamespace
import sys
import time

import numpy as np

from k6_install import k6mod, Serials, open_port
from k6_live import LiveLink
from k6_pa11_pcm import export_capture
from k6_port_lock import serial_lock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
PCM_SOURCE=ROOT/"c/k6/mod/pa11pcm_fast.c"
PCM_RF_SOURCE=ROOT/"c/k6/mod/pa11pcm_rf_monitor.c"
PCM_RF_LONG_SOURCE=ROOT/"c/k6/mod/pa11pcm_rf_monitor_full.c"


def tone_profile(samples, fs):
    """Report tone evidence; for full packets, accept CRC-verified AX.25 only."""
    x=np.asarray(samples,dtype=np.float64)
    if x.size<256 or not 6000<float(fs)<192000:
        raise ValueError("invalid PCM")
    x=x-np.polyval(np.polyfit(np.arange(x.size),x,1),np.arange(x.size))
    spec=np.abs(np.fft.rfft(x*np.hanning(x.size)))**2
    bins=np.fft.rfftfreq(x.size,1/float(fs))
    def band(lo,hi):
        sel=(bins>=lo)&(bins<=hi)
        return spec[sel],bins[sel]
    mark,fm=band(1050,1350)
    space,fs_=band(2050,2350)
    broad,fb=band(300,3000)
    noise,_=band(3000,5500)
    noise_mean=float(np.median(noise)) if noise.size else 1.
    def describe(a,f):
        return {
            "peak_frequency_hz":round(float(f[np.argmax(a)]),1),
            "peak_to_highband_noise_db":round(float(10*np.log10(
                max(float(np.max(a)),1e-12)/max(noise_mean,1e-12))),1),
            "integrated_power":round(float(np.sum(a)),1),
        }
    result=dict(
        samples=len(x),rate_hz=round(float(fs),2),
        rms_counts=round(float(np.std(x)),2),
        mark_1200=describe(mark,fm),
        space_2200=describe(space,fs_),
        strongest_audio_frequency_hz=round(float(fb[np.argmax(broad)]),1),
        capture_seconds=round(float(len(x)/fs),4),
        note=("Frequency/energy only; short sample cannot hold AX.25."
              if len(x)/fs<.5 else
              "Long sample; only CRC-valid AX.25 counts as a decoded frame."),
    )
    if len(x)/fs>=.5:
        from modem import aprs, bell202_clock
        from k6_d74_iq_decode import find_flag_and_frames
        # The adaptive PLL and independent symbol-clock/phase sweep are
        # complementary. On the first physical full-packet PA11 capture,
        # the PLL missed one CRC-valid AX.25 frame, while the phase sweep
        # recovered it. Never use HDLC flags alone as proof of a packet.
        adaptive=bell202_clock.decode(x,fs)
        got={}
        for hit in adaptive["frames"]:
            frame=hit["frame"]
            got[frame.hex()]=dict(
                ax25=aprs.describe(frame),hex=frame.hex(),
                decoder="adaptive-clock",start_s=hit["start_s"],
                end_s=hit["end_s"],
                acquisition_baud=hit["acquisition_baud"],
                final_clock_baud=hit["final_clock_baud"])
        for t,frame in aprs.decode_any(x,fs,deemph=(.8,.9,.95,.98)):
            got.setdefault(frame.hex(),dict(end_s=round(t,3),
                    ax25=aprs.describe(frame),hex=frame.hex(),decoder="PLL"))
        sweep=find_flag_and_frames(x,fs)
        for frame in sweep["frames"]:
            # Preserve verified frame boundaries from the symbol-clock
            # path; the older adaptive PLL can still provide end_s.
            got.setdefault(frame["hex"],frame)
        result["adaptive_acquisition_flags"]=adaptive["max_acquisition_flags"]
        result["adaptive_candidates_tested"]=adaptive["candidates_tested"]
        result["max_hdlc_flags"]=sweep["max_flag_count"]
        result["best_flag_baud"]=sweep["best_flag_baud"]
        result["crc_valid_ax25_frames"]=len(got)
        result["frames"]=list(got.values())
    return result


def ready(status, expected_hz):
    if status["transmitting"] or not status["standby_idle"] or status["sleeping"]:
        raise RuntimeError("K6 must be idle, awake and RX-only")
    v=status["vfos"][status["master"]]
    if v["hz"]!=expected_hz or v["mode"]!="FM":
        raise RuntimeError(f"Expected RX FM at {expected_hz} Hz; got {v}")


def next_squelch_rise(link, deadline, poll_s):
    """Wait for a closed-to-open transition without reconfiguring squelch."""
    was_open=bool(link.status()["squelch_open"])
    if was_open:
        print("Channel already open: waiting for it to close first",flush=True)
    while time.monotonic()<deadline:
        state=link.status()
        if state["transmitting"]:
            raise RuntimeError("K6 TX detected; aborting RX-only bench")
        opened=bool(state["squelch_open"])
        if opened and not was_open:
            return state
        was_open=opened
        time.sleep(poll_s)
    raise TimeoutError("No new squelch-open event within bounded capture window")


def capture_once(link, serials, code, entry, out_dir, index, expected_samples=1024):
    serials.advance_after(link.serial_watermark())
    serial=serials.next()
    if not 1<=serial<=0xffffffff:
        raise RuntimeError("RAM job serial exhausted")
    envelope=k6mod.image(code,entry,serial,None,level=2)
    print(f"RX event: executing bounded RAM-only PA11 capture, job={serial}",flush=True)
    result=link.run_ram(envelope,timeout=90 if expected_samples==8192 else 45,
        on_report=lambda line: print("K6 "+line,flush=True) if line.startswith("pa11wait ") else None)
    if not result["returned"] or result["result"]!=expected_samples:
        raise RuntimeError(f"PA11 capture failed, job={serial}; do NOT retry blindly: {result}")
    stem=out_dir/f"pa11-d74-{index:02d}"
    raw=stem.with_suffix(".json")
    with raw.open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2)
        f.write("\n")
    summary=export_capture(raw,stem)
    with np.load(stem.with_suffix(".npz")) as values:
        spectrum=tone_profile(values["samples"],summary["measured_sample_rate_hz"])
    spectrum["job_id"]=serial
    spectrum["capture_index"]=index
    with (out_dir/f"pa11-d74-{index:02d}-tones.json").open("x",encoding="utf-8") as f:
        json.dump(spectrum,f,indent=2)
        f.write("\n")
    print(json.dumps(spectrum,indent=2),flush=True)
    return spectrum


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port",default="/dev/ttyUSB0")
    p.add_argument("--expected-hz",type=int,default=144390000)
    p.add_argument("--timeout",type=float,default=90,
                   help="maximum seconds to wait for squelch event (max 180)")
    p.add_argument("--poll",type=float,default=0.06)
    p.add_argument("--trigger",choices=("rf","squelch"),default="rf",
                   help="rf: on-device RSSI trigger, avoids upload lag; squelch: legacy host trigger")
    p.add_argument("--captures",type=int,default=1)
    p.add_argument("--full-packet",action="store_true",
                   help="8192 8-bit K6 samples (~0.9 s) and CRC-verified AX.25 decode; requires RF trigger")
    p.add_argument("--out-dir",type=Path,required=True)
    args=p.parse_args()
    if not 1<=args.timeout<=180 or not .025<=args.poll<=.5 or not 1<=args.captures<=3:
        p.error("timeout 1..180, poll .025..0.5, captures 1..3")
    if args.out_dir.exists() and list(args.out_dir.glob("pa11-d74-*.json")):
        p.error("refusing to overwrite a previous capture")
    args.out_dir.mkdir(parents=True,exist_ok=True)
    if args.full_packet and args.trigger!="rf":
        p.error("--full-packet requires the on-device RF trigger")
    source=(PCM_RF_LONG_SOURCE if args.full_packet else
            PCM_RF_SOURCE if args.trigger=="rf" else PCM_SOURCE)
    expected_samples=8192 if args.full_packet else 1024
    code,entry=k6mod.build(str(source))
    if k6mod.source_level(str(source))!=2:
        raise RuntimeError("Unexpected sample module API")
    with serial_lock(args.port), open_port(SimpleNamespace(port=args.port)) as port:
        link=LiveLink(port,timeout=1.5)
        flags=set(link.capabilities()["features"])
        caps=link.module_capabilities()
        if "ram_run" not in flags or not caps.get("cable_only"):
            raise RuntimeError("Requires cable-only RAM-run firmware")
        ready(link.status(),args.expected_hz)
        serials=Serials()
        deadline=time.monotonic()+args.timeout
        print(f"PREPARING: K6 RX at {args.expected_hz/1e6:.3f} MHz; "
              f"trigger={args.trigger}. Wait for the 'K6 pa11wait armed' line "
              "before transmitting when using RF mode.",flush=True)
        captures=[]
        for index in range(1,args.captures+1):
            if args.trigger=="squelch":
                event=next_squelch_rise(link,deadline,args.poll)
                print(f"SQUELCH OPEN: RSSI {event['rssi_dbm']} dBm; "
                      "starting RAM module",flush=True)
            captures.append(capture_once(link,serials,code,entry,args.out_dir,index,
                                         expected_samples=expected_samples))
            state=link.status()
            if state["transmitting"]:
                raise RuntimeError("Unexpected K6 TX after receive capture")
            print(f"Saved capture {index}/{args.captures}",flush=True)
        print(json.dumps(dict(receive_only=True,captures=captures,
                  output=str(args.out_dir),timestamp_utc=datetime.now(timezone.utc).isoformat()),
                  indent=2),flush=True)


if __name__=="__main__":
    try:main()
    except Exception as exc:
        print(f"PA11 RX trigger stopped: {type(exc).__name__}: {exc}",
              file=sys.stderr,flush=True)
        raise SystemExit(1)
