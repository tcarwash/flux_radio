#!/usr/bin/env python3
"""Read-only RX register snapshot through the AIOC with PTT safely deasserted.

Defaults to preview. --execute launches a tiny API2 RAM-only snapshot module;
it never transmits, changes RFIC registers, or writes flash/SPI. Firmware
must advertise cable-only transient RAM execution. Does NOT test live GP0.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import serial

from k6_aioc_probe import discover
from k6_install import Serials
from k6_live import LiveLink
from k6_port_lock import serial_lock
from modem import k6mod

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/"c/k6/mod/gp0_gain_rx_regs.c"


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--serial", required=True, help="USB serial number of the AIOC")
    ap.add_argument("--execute", action="store_true", help="One transient RAM API2 module launch")
    ap.add_argument("--output", type=Path, help="Save unique private JSON result")
    a=ap.parse_args()
    devices=[d for d in discover() if d["serial"]==a.serial]
    if len(devices)!=1 or len(devices[0]["serial_by_id"])!=1:
        ap.error("AIOC not found or stable serial port ambiguous")
    if a.output and a.output.exists():
        ap.error("Refusing to overwrite existing evidence")
    code,entry=k6mod.build(SRC)
    assert k6mod.source_level(SRC)==2 and entry==0 and len(code)<1024
    print(f"Prepared RX-only 540-byte class RAM module: {len(code)} bytes, level 2, entry {entry}")
    if not a.execute:
        print("PREVIEW ONLY: no serial port opened and no module run")
        return
    port=devices[0]["serial_by_id"][0]
    with serial_lock(port,operation="AIOC read-only GP0 RX register RAM snapshot"):
        s=serial.Serial(port=None,baudrate=115200,timeout=.05,write_timeout=.5,exclusive=True)
        s.dtr=False
        s.rts=True
        s.port=port
        try:
            s.open()
            s.dtr=False
            s.rts=True
            link=LiveLink(s,timeout=2.0)
            status=link.status()
            if status["transmitting"] or not status["standby_idle"] or status["vfos"][status["master"]]["hz"]!=443500000:
                raise RuntimeError("Refused: transmitter active, not standby, or wrong VFO")
            info=link.info()
            caps=link.module_capabilities()
            features=link.capabilities()["features"]
            if not caps["cable_only"] or not {"ram_run","ram_status"}.issubset(features) or info["protocol"]!=5:
                raise RuntimeError("Refused: current firmware does not support verified cable-only RAM execution")
            serials=Serials()
            serials.advance_after(link.serial_watermark())
            job=serials.next()
            image=k6mod.image(code,entry,job,None,level=2)
            result=link.run_ram(image,timeout=7.0,on_report=lambda line: print("RFIC",line,flush=True))
            print("RUN_RESULT",json.dumps(result,sort_keys=True),flush=True)
            final=link.status()
            if final["transmitting"] or not final["standby_idle"]:
                raise RuntimeError("Radio did not return to idle; manual inspection required")
            record={"radio_build_id":info["build_id"].hex() if info["build_id"] else None,
                    "usb_serial":a.serial,"one_time_ram_execution":True,"transmitted":False,
                    "firmware_or_spi_flash_modified":False,"result":result,"final_status":final}
            if a.output:
                a.output.parent.mkdir(parents=True,exist_ok=True)
                with a.output.open("x") as f:json.dump(record,f,indent=2)
                print("WROTE",a.output)
        finally:
            if s.is_open:
                s.dtr=False
                s.rts=True
                s.close()
    print("AIOC serial closed with DTR=0, RTS=1; no PTT command sent")


if __name__ == "__main__":
    main()
