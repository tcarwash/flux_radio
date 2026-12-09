#!/usr/bin/env python3
"""Bounded one-port K6 native-module remote GUI diagnostic.

Launch an installed module, send logical key taps while it executes, capture
its real 128x64 framebuffer, then request EXIT. No transmitter commands.
Can also attach to a module opened from the keypad with --attach.
"""
import argparse
import json
import struct
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from PIL import Image
from k6_install import InstallError,open_port
from k6_live import LiveLink,RUN,RUN_EVENT,KEY_NAMES
from k6_port_lock import serial_lock

def write_screen(d, dst,scale=4):
    if len(d)!=1024:raise InstallError("Expected 1024 bytes from LCD")
    pixels=bytearray(128*64)
    for page in range(8):
        for x in range(128):
            b=d[page*128+x]
            for y in range(8):
                pixels[(page*8+y)*128+x]=255 if b&(1<<y) else 0
    im=Image.frombytes("L",(128,64),bytes(pixels))
    if scale>1:im=im.resize((128*scale,64*scale),Image.Resampling.NEAREST)
    dst.parent.mkdir(parents=True,exist_ok=True)
    im.save(dst)
    return len(d),sum(x>0 for x in pixels)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port",required=True,
                   help="explicit verified radio cable, preferably /dev/serial/by-id/...")
    p.add_argument("--slot",type=int,default=0)
    p.add_argument("--allow-other-slot",action="store_true",
                   help="explicitly allow modules other than verified RX-only SURF (0,27); they may TX")
    p.add_argument("--attach",action="store_true",help="Use an already-running module")
    p.add_argument("--keys",default="1,1,1,1,1,1",help="Comma-separated remote keys")
    p.add_argument("--out",type=Path,default=Path("/tmp/k6-module-ui"))
    p.add_argument("--delay",type=float,default=0.35)
    p.add_argument("--max-seconds",type=float,default=20)
    a=p.parse_args()
    keys=[k.strip().upper() for k in a.keys.split(',') if k.strip()]
    if not 0<=a.slot<32 or not 0.3<=a.delay<=2 or not 1<a.max_seconds<=60 or len(keys)>30:
        p.error("Invalid bounded module run")
    if any(k not in KEY_NAMES for k in keys):
        p.error("Refusing invalid logical key; remote PTT is not supported")
    if a.slot not in (0,27) and not a.allow_other_slot:
        p.error("Refusing unqualified module slot; use --allow-other-slot after checking TX policy")
    with serial_lock(a.port), open_port(SimpleNamespace(port=a.port)) as port:
        link=LiveLink(port,timeout=2.3)
        caps=link.capabilities()["features"]
        if "module_ui" not in caps:
            p.error("Running firmware lacks native module UI")
        state=link.status()
        if state["transmitting"] or state["sleeping"]:
            p.error("Radio is transmitting or sleeping; refusing remote UI test")
        if not a.attach and not state["standby_idle"]:
            p.error("Radio is not in idle standby; refusing another module launch")
        if not a.attach:
            link.request(RUN,a.slot|0x100)
            runseq=link.seq
            link.track_ui_run(runseq)
            time.sleep(.7)
        else:runseq=None
        started=time.monotonic()
        frames=[];done=False;ret_code=None;returned=False
        try:
            for n,k in enumerate([""]+keys):
                if time.monotonic()-started>a.max_seconds:break
                if k:link.virtual_key(k);time.sleep(a.delay)
                dst=a.out/(f"frame-{n:02d}-{k or 'start'}.png")
                stats=write_screen(link.screenshot(),dst)
                frames.append(dict(n=n,key=k,path=str(dst),bytes=stats[0],lit_pixels=stats[1]))
                print(json.dumps(frames[-1]),flush=True)
        finally:
            if not a.attach:
                try:
                    print("EXIT",link.virtual_key("EXIT"),flush=True)
                except Exception as exc:
                    print("EXIT request failed; radio may still be running:",exc,file=sys.stderr,flush=True)
            if runseq is not None:
                # Preserve RUN_EVENT messages interleaved with screenshot
                # replies instead of misclassifying a standby state.
                deadline=time.monotonic()+5
                pending=link.take_ui_run_events(runseq)
                while time.monotonic()<deadline:
                    result=pending.pop(0) if pending else link._frame(deadline)
                    if result is None:break
                    cmd,seq,data=result
                    if cmd!=RUN_EVENT or seq!=runseq:continue
                    if data and data[0]==0 and len(data)<=61:
                        print("MODULE_REPORT",data[1:].decode("utf-8","replace"),flush=True)
                    elif data and data[0]==1 and len(data)==11:
                        slot,load,returned_flag,ret=struct.unpack("<BiBi",data[1:])
                        if slot!=a.slot or returned_flag not in (0,1):
                            raise InstallError("Malformed module completion; outcome unknown")
                        returned=bool(returned_flag)
                        ret_code=ret if returned else None
                        done=True
                        print("MODULE_COMPLETION",json.dumps({
                            "slot":slot,"load":load,"returned":returned,
                            "result":ret_code,
                            "success":returned and ret_code is not None and ret_code>=0,
                        }),flush=True)
                        break
                    else:
                        raise InstallError("Invalid module event; outcome unknown")
        if runseq is not None and not done:
            # A failed module can still leave the radio in standby.
            # Report safe recovery, but never count it as execution.
            for _ in range(8):
                try:
                    state=link.status()
                    if state["standby_idle"] and not state["transmitting"]:
                        print("RETURN_STANDBY_ONLY",json.dumps({
                            "standby_idle":True,
                            "transmitting":False,
                            "radio_module_completion_event_seen":False,
                            "success":False,
                        }),flush=True)
                        break
                except InstallError:
                    pass
                time.sleep(.25)
            print("WARNING: module completion not verified; status alone is not success",
                  file=sys.stderr)
    return 0 if a.attach or (done and returned and ret_code is not None and ret_code>=0) else 2

if __name__=="__main__":sys.exit(main())
