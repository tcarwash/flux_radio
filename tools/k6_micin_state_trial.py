#!/usr/bin/env python3
"""One guarded 70-cm FD6818B MICIN-ADC state probe over lab-only RAM API26.

Default RX-only: proves callback refuses MICIN enable outside TX. The --pa-off
mode allows a brief LOW-power TX initiation before the PA is disabled, then
checks MIC ADC + voice-filter readback and restores RX. No audio waveform,
no production claims, no automatic retries, no SPI writes by the module.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
import time

import serial
from k6_install import Serials
from k6_live import LiveLink
from modem import k6mod

ROOT=Path(__file__).resolve().parents[1]
TARGET=433_500_000
SOURCE={
    "rx-only":ROOT/"c/k6/mod/txmicstate.c",
    "pa-off":ROOT/"c/k6/mod/txmicstate_lab.c",
}

def execute(mode,*,device="/dev/ttyUSB0"):
    source=SOURCE[mode]
    code,entry=k6mod.build(str(source))
    if k6mod.source_level(str(source))!=26:
        raise RuntimeError("Refusing module with unexpected ABI level")
    result={"mode":mode,"frequency_hz":TARGET,"module_source":str(source),
            "module_bytes":len(code),"temporary_ram":True,"spi_module_install":False,
            "waveform_injected":False,"hardware_load_swr_measured":False,
            "attended_bench_ack":True}
    with serial.Serial(device,115200,timeout=.05) as port:
        link=LiveLink(port,timeout=3)
        before=link.status()
        caps=link.module_capabilities()
        result["radio_before"]=before
        result["firmware_build_id"]=caps.get("build_id")
        if not caps.get("cable_only") or caps.get("module_api_max")!=26:
            raise RuntimeError("Experimental cable-only API26 firmware required")
        vfo=before["vfos"][before["master"]]
        if (not before["standby_idle"] or before["transmitting"] or
            before["squelch_open"] or before["sleeping"] or
            before["battery_volts"]<7.0 or vfo["memory"] or
            vfo["mode"]!="FM" or vfo["hz"]!=146_560_000):
            raise RuntimeError("Original VFO not in known safe RX state")
        err=None
        try:
            state=link.tune(TARGET)
            result["radio_70cm_preflight"]=state
            if (state["transmitting"] or state["squelch_open"] or
                state["rssi_dbm"]>=-85 or
                state["vfos"][state["master"]]["hz"]!=TARGET):
                raise RuntimeError("70cm channel busy or tune did not settle")
            serials=Serials()
            serials.advance_after(link.serial_watermark())
            job=serials.next()
            if job>0xffffffff:
                raise RuntimeError("Module serial watermark exhausted")
            envelope=k6mod.image(code,entry,job,None,level=26)
            result["job_id"]=job
            result["run"]=link.run_ram(envelope,timeout=12,
                allow_higher_api=True,baseline=False,
                on_report=lambda line:print(f"module: {line}",file=sys.stderr,flush=True))
            if not result["run"].get("returned"):
                raise RuntimeError("RAM job completion unknown; inspect ram-status before repeating")
        except Exception as exc:
            err=repr(exc)
        finally:
            try:
                state=link.status()
                result["radio_post_run"]=state
                if state["transmitting"]:
                    raise RuntimeError("Radio still reports TX; manual de-key/kill required")
                result["radio_restored"]=link.tune(vfo["hz"])
                restored=result["radio_restored"]
                if (restored["transmitting"] or
                    restored["vfos"][restored["master"]]["hz"]!=vfo["hz"]):
                    raise RuntimeError("Original receive VFO not restored")
            except Exception as exc:
                err=(err or "")+"; restore failure: "+repr(exc)
        if err:result["error"]=err
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode",choices=tuple(SOURCE),default="rx-only")
    p.add_argument("--confirm-attended-bench",action="store_true",required=True)
    p.add_argument("--confirm-pa-off-probe",action="store_true")
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    if args.mode=="pa-off" and not args.confirm_pa_off_probe:
        p.error("--pa-off mode needs --confirm-pa-off-probe")
    if args.out.exists():
        p.error("Report already exists; refusing repeat")
    result=execute(args.mode)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))
    if result.get("error") or not result.get("run",{}).get("returned"):
        return 2
    return 0 if result["run"].get("result")==1 else 1

if __name__=="__main__":
    sys.exit(main())
