#!/usr/bin/env python3
"""Receive-only K6 70-cm RSSI survey, volatile CAT VFO tuning and restoration.

No transmit/flash/SPI writes; calls only high-level live-serial tune/status.
Short readings are not proof of a vacant channel and may include device AGC.
"""
import argparse
import json
import time
from pathlib import Path
import serial
from k6_live import LiveLink

FREQUENCIES=(433_500_000,440_850_000,446_075_000,446_125_000,446_150_000,446_175_000)

def scan(link,frequencies=FREQUENCIES,samples=3,settle=.25):
    old=link.status()
    initial=old["vfos"][old["master"]]
    if old["transmitting"] or not old["standby_idle"] or old["sleeping"]:
        raise RuntimeError("Not idle RX")
    if initial["memory"] or initial["mode"]!="FM":
        raise RuntimeError("Active side not VFO FM, cannot restore reliably")
    data=[]
    restored=None
    error=None
    try:
        for hz in frequencies:
            state=link.tune(hz)
            if state["transmitting"] or state["vfos"][state["master"]]["hz"]!=hz:
                raise RuntimeError(f"Tune {hz} did not settle")
            time.sleep(settle)
            readings=[]
            for _ in range(samples):
                s=link.status()
                if s["transmitting"] or s["vfos"][s["master"]]["hz"]!=hz:
                    raise RuntimeError("Unexpected radio state during RX scan")
                readings.append({"rssi_dbm":s["rssi_dbm"],"squelch_open":s["squelch_open"]})
                time.sleep(.15)
            data.append({"frequency_hz":hz,"readings":readings})
    except Exception as e:
        error=repr(e)
    finally:
        try:
            restored=link.tune(initial["hz"])
            if restored["transmitting"] or restored["vfos"][restored["master"]]["hz"]!=initial["hz"]:
                raise RuntimeError("Original VFO not restored")
        except Exception as e:
            error=(error or "")+"; restore:"+repr(e)
    return {"rx_only":True,"original_vfo":initial,
            "samples_per_frequency":samples,"frequency_results":data,
            "restored_status":restored,"error":error}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out",type=Path,required=True)
    a=ap.parse_args()
    if a.out.exists():raise SystemExit("Refusing to overwrite prior scan")
    with serial.Serial("/dev/ttyUSB0",115200,timeout=.05) as port:
        result=scan(LiveLink(port,timeout=2.5))
    a.out.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))
    if result["error"]:raise SystemExit("Scan failed; see recorded error and restore")
if __name__=="__main__":main()
