#!/usr/bin/env python3
"""One bounded FD6818B module TX and air-coupled RTL-SDR IQ capture.

Explicitly armed physical bench use ONLY. No automated retries, no flash.
Requires user-provided dummy load, independent firmware watchdog, known
build, quiet 433.500 MHz, and verified live module slot. Saves raw IQ and
manifest, then always attempts to restore the selected VFO to 144.390 MHz.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import time
from types import SimpleNamespace

import numpy as np
from k6_live import LiveLink, open_port
from k6_port_lock import serial_lock
from k6_fsk_rf_record import RtlCapture, summarize_raw_iq

BUILD_ID="95d6b260d4122287"
LAB_HZ=433_500_000
RECEIVER_HZ=433_750_000
DEFAULT_VFO_HZ=144_390_000
FS=1_024_000
ALLOWED_SLOTS={23,26,27,28,29,30}


def ready(status:dict, caps:dict, slot:int)->bool:
    if slot not in ALLOWED_SLOTS:
        return False
    if caps.get("build_id")!=BUILD_ID or not caps.get("fsk_rx") or caps.get("module_api_max",0)<3:
        return False
    idx=status.get("watching")
    return (idx in (0,1)
            and status.get("standby_idle") is True
            and status.get("transmitting") is False
            and status.get("sleeping") is False
            and status["vfos"][idx].get("hz")==DEFAULT_VFO_HZ
            and status["vfos"][idx].get("memory") is False)


def once(slot:int,prefix:Path,*,seconds:float=4.0,port_path:str="/dev/ttyUSB0",
         enabled:bool=False)->dict:
    if not enabled:
        raise ValueError("physical RF bench requires explicit --transmit-on-dummy-load")
    if slot not in ALLOWED_SLOTS or not 2<=seconds<=6:
        raise ValueError("bounded slot and duration required")
    if any(prefix.with_suffix(ext).exists() for ext in (".npy",".json")):
        raise FileExistsError("refusing capture overwrite")
    prefix.parent.mkdir(parents=True,exist_ok=True)
    log={"slot":slot,"target_hz":LAB_HZ,"center_hz":RECEIVER_HZ,
         "sample_rate_hz":FS,"dummy_load_user_confirmed":True,
         "sdr_air_coupled":True,"rf_calibrated":False,"tx_requests":0,
         "vfo_restored":False,"modem_frame_confirmed":False,
         "captures_sdr_iq":False,"software_capture_tool":"k6_tx_sdr_bench.py",
         "notes":["SDR frequency offset includes its oscillator error",
                  "No absolute power or spectral mask measurement",
                  "A successful firmware response is not an independent bit decode"]}
    raw=None
    try:
        with serial_lock(port_path),open_port(SimpleNamespace(port=port_path)) as port:
            radio=LiveLink(port)
            initial=radio.status()
            caps=radio.module_capabilities()
            log["before"]=initial
            log["module_capabilities"]=caps
            if not ready(initial,caps,slot):
                raise RuntimeError("wrong image, state, frequency or slot; no TX")
            # Reading module metadata through the PACKED library never alters SPI.
            hdr=radio.library_read(slot,16)
            if hdr[:4]!=b"K6M\x01" or hdr[13]!=1 or hdr[15]!=slot or hdr[12]>caps["module_api_max"]:
                raise RuntimeError("module slot empty/unsupported; no TX")
            log["module_header"]=hdr.hex()
            tuned=False
            try:
                status=radio.tune(LAB_HZ)
                tuned=True
                log["tuned"]=status
                if status["transmitting"] or status["vfos"][status["watching"]]["hz"]!=LAB_HZ or status["rssi_dbm"]>-85:
                    raise RuntimeError("unsafe tuned state or busy frequency")
                with RtlCapture(center_hz=RECEIVER_HZ,fs=FS,gain_tenth_db=0) as sdr:
                    pre=summarize_raw_iq(sdr.read(.45))
                    log["sdr_preflight"]=pre
                    if pre["potential_occupied_or_overloaded"]:
                        raise RuntimeError("SDR channel occupied or clipping")
                    with ThreadPoolExecutor(max_workers=1) as executor:
                        recording=executor.submit(sdr.read,seconds)
                        time.sleep(.65)
                        log["tx_requests"]=1
                        try:
                            outcome=radio.run_module(slot,timeout=12.,allow_higher_api=True,
                                on_report=lambda s:print("MODULE:",s,flush=True))
                            log["module_result"]=outcome
                            log["modem_frame_confirmed"]=bool(outcome["returned"]
                                   and (outcome["result"]==0 or outcome["result"]==64))
                            print("MODULE COMPLETION:",outcome,flush=True)
                        except Exception as exc:
                            # Never automatically retry an unknown TX result.
                            log["module_error"]=f"{type(exc).__name__}: {exc}"
                            print("MODULE ERROR (NO RETRY):",log["module_error"],flush=True)
                        raw=recording.result(timeout=18)
            finally:
                if tuned:
                    after=radio.status()
                    log["after_tx"]=after
                    if after["transmitting"]:
                        log["emergency"]="TX active: VFO deliberately NOT changed"
                        print("ALERT: TX active; local RF abort needed",flush=True)
                    else:
                        original=radio.tune(DEFAULT_VFO_HZ)
                        log["restored"]=original
                        log["vfo_restored"]=bool(not original["transmitting"]
                            and original["vfos"][original["watching"]]["hz"]==DEFAULT_VFO_HZ)
    except Exception as exc:
        log["error"]=f"{type(exc).__name__}: {exc}"
        print("TRIAL FAILED:",log["error"],flush=True)
    finally:
        if raw is not None:
            np.save(prefix.with_suffix(".npy"),raw,allow_pickle=False)
            log["captures_sdr_iq"]=True
            log["capture_seconds_actual"]=round(len(raw)/(2*FS),5)
            log["capture_complex_samples"]=len(raw)//2
            log["raw_u8_sha256"]=hashlib.sha256(raw.tobytes()).hexdigest()
            log["npy_sha256"]=hashlib.sha256(prefix.with_suffix(".npy").read_bytes()).hexdigest()
        prefix.with_suffix(".json").write_text(json.dumps(log,indent=2)+"\n")
    return log


def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--slot",type=int,choices=sorted(ALLOWED_SLOTS),required=True)
    ap.add_argument("--prefix",type=Path,required=True)
    ap.add_argument("--seconds",type=float,default=4.0)
    ap.add_argument("--port",default="/dev/ttyUSB0")
    ap.add_argument("--transmit-on-dummy-load",action="store_true")
    args=ap.parse_args(argv)
    result=once(args.slot,args.prefix,seconds=args.seconds,
                port_path=args.port,enabled=args.transmit_on_dummy_load)
    print("TRIAL:",json.dumps({"requests":result["tx_requests"],
                              "frame_confirmed":result["modem_frame_confirmed"],
                              "iq":result["captures_sdr_iq"],
                              "restored":result["vfo_restored"],
                              "error":result.get("error"),
                              "module_error":result.get("module_error")},indent=2))
    return 0 if (result["modem_frame_confirmed"] and result["captures_sdr_iq"] and result["vfo_restored"]) else 1


if __name__=="__main__":
    raise SystemExit(main())
