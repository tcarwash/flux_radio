#!/usr/bin/env python3
"""One-shot attended K6 GP0 bench firmware flash over an AIOC UART.

Requires an explicit --execute AND --dummy-load-confirmed.  The radio's
STABLE AIOC port is opened with PTT-safe DTR/RTS state before open.
No modules are executed and there is no automatic TX.

This is only a bench experiment. A boot failure may require the operator
to power-cycle with Side Keys 1+2 into the stock UPDATE bootloader.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import serial
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from k6_build_identity import image_build_id
from k6_port_lock import serial_lock
from k6_live import LiveLink, LiveUnavailable
from k6_install import (Cable, CABLE_HANDSHAKE, CMD_END, InstallError,
                        catch_window, BOOT_HELLO, BOOT_COUNT, BOOT_DATA,
                        BOOT_END, BOOT_PACKAGE, ACK, boot_frame, boot_call,
                        boot_answer)
from k6_user_store_migrate import BASE, END, locations

PORT="/dev/serial/by-id/usb-AIOC_All-In-One-Cable_e6af84bd-if04"
PRIVATE=Path("/home/tyler/flux-bench/sotto-aioc-20261205")
IMAGE=PRIVATE/"firmware-gp0-pga-compact-raw-20261205/flux-gp0-pga-compact-raw.bin"
ROLLBACK=Path("/home/tyler/flux-bench/tx35-pa-apc-points-20261201/original-firmware-d51e645b7196bbc0.bin")
SNAPSHOT=PRIVATE/"backup-before-pga/spi-current-20261205.bin"
AUDIT=PRIVATE/"backup-before-pga/gp0-pga-fresh-preflash-audit.json"

EXPECTED_IMAGE_HASH="be6774aef918b9a8eeb911e685e33f5157f84b2a98af6a3dee363f1cb3bea942"
EXPECTED_SPI_HASH="e0d6640c81d9933309c0ca2c37a3120a04f1fd2f7d0d4df2d748ddd72d81071f"
EXPECTED_ROLLBACK_HASH="2f839cbefafac6fa590a0a49e7cb963ba6cef6883b446808cb091e575f295665"
TARGET_BUILD_ID="e966028bfd0b617e"
BASELINE_BUILD_ID="d51e645b7196bbc0"

def sha(p:Path)->str:
    return hashlib.sha256(p.read_bytes()).hexdigest()

def preflight():
    a=json.loads(AUDIT.read_text())
    for path,digest in ((IMAGE,EXPECTED_IMAGE_HASH),(ROLLBACK,EXPECTED_ROLLBACK_HASH),
                        (SNAPSHOT,EXPECTED_SPI_HASH)):
        if not path.is_file() or sha(path)!=digest:
            raise RuntimeError(f"Refusing: altered/missing qualified artifact {path}")
    image=IMAGE.read_bytes()
    backup=SNAPSHOT.read_bytes()
    if (a["result"]!="PASS" or a["automated_flash_authorized"] is not False or
        a["experimental_firmware_sha256"]!=EXPECTED_IMAGE_HASH or
        a["fresh_spi_sha256"]!=EXPECTED_SPI_HASH or
        a["rollback_firmware_sha256"]!=EXPECTED_ROLLBACK_HASH or
        len(backup)!=2097152 or
        image_build_id(image)!=TARGET_BUILD_ID or
        image_build_id(ROLLBACK.read_bytes())!=BASELINE_BUILD_ID or
        not 110000<=len(image)<=122880):
        raise RuntimeError("Refusing: failed exact-image/SPI/rollback audit consistency")
    # Compare backup's two current KUL2 directory sectors to later live reads.
    directory=locations(backup[BASE:END])
    if len(directory)!=27:raise RuntimeError("Unexpected KUL2 catalog count")
    return image,backup,directory

def safe_open():
    s=serial.Serial(port=None,baudrate=115200,timeout=0.035,
                    write_timeout=0.5,exclusive=True)
    # AIOC uses separate hardware key controls; no pyserial DTR PTT assertions.
    s.dtr=False
    s.rts=True
    s.port=PORT
    s.open()
    s.dtr=False
    s.rts=True
    return s

def reset_boot_info(s, expected_build, *, attempts=12):
    s.baudrate=115200
    s.reset_input_buffer()
    last=None
    for _ in range(attempts):
        try:
            live=LiveLink(s,timeout=1.1)
            info=live.info()
            st=live.status()
            if info["build_id"] is None or info["build_id"].hex()!=expected_build:
                raise RuntimeError(f"Radio booted unexpected image: {info!r}")
            if not st["standby_idle"] or st["transmitting"]:
                raise RuntimeError("Radio not idle / unexpected TX after boot")
            return live,info,st
        except (InstallError,LiveUnavailable,serial.SerialException,OSError) as e:
            last=e
            time.sleep(0.45)
    raise RuntimeError(f"Live protocol unavailable after flash; "
                       f"DO NOT RETRY BLINDLY. Physical stock UPDATE recovery may be needed. Last: {last}")

def paced_boot_flash(port, image:bytes, log=print):
    """AIOC-confirmed 64B/6ms CDC paced packets; fail on the first non-ACK.

    The exact stock MCU bootloader accepted 102/102 paced firmware blocks
    with live original-build verification on 2026-12-05. Single 1KB CDC
    writes failed with non-ACK code 0x03 for the same rollback image.
    """
    n=(len(image)+BOOT_PACKAGE-1)//BOOT_PACKAGE
    if not 1<=n<=120:
        raise ValueError("Refusing unexpected K6 MCU firmware size")
    # The stock bootloader can be slow to answer immediately after the
    # 200ms UPDATE handshake. HELLO and COUNT are non-DATA and may be
    # safely repeated, unlike a completed flash DATA block.
    time.sleep(.18)
    boot_call(port,BOOT_HELLO,0,b"BOOTLOADER",retries=4,timeout=1.5)
    boot_call(port,BOOT_COUNT,0,bytes([n]),retries=3,timeout=1.5)
    log("PACED_BOOT_COUNT_ACCEPTED",n)
    for seq in range(n):
        frame=boot_frame(BOOT_DATA,seq,
                         image[seq*BOOT_PACKAGE:(seq+1)*BOOT_PACKAGE].ljust(BOOT_PACKAGE,bytes(1)))
        if len(frame)!=1032:raise AssertionError("Unexpected K6 stock bootloader packet size")
        port.reset_input_buffer()
        for start in range(0,len(frame),64):
            nbytes=port.write(frame[start:start+64])
            if nbytes != len(frame[start:start+64]):
                raise InstallError("AIOC short USB serial write")
            if start+64<len(frame):time.sleep(.006)
        answer=boot_answer(port,2.0)
        if answer!=(BOOT_DATA,ACK):
            raise InstallError("Paced AIOC firmware packet refused: seq="+str(seq)+
                               " response="+repr(answer))
        if seq%8==7 or seq==n-1:
            log("PACED_BOOT_ACK",seq+1,n)
    boot_call(port,BOOT_END,0,b"",retries=2,timeout=2,quiet_ok=True)
    log("PACED_BOOT_END_SENT",n)

def run():
    image,backup,directory=preflight()
    result={"operation":"GP0 experimental MCU bench flash",
            "image_sha256":EXPECTED_IMAGE_HASH,
            "rollback_sha256":EXPECTED_ROLLBACK_HASH,
            "spi_snapshot_sha256":EXPECTED_SPI_HASH,
            "ptt_requested":False,"module_executed":False,"radio_spi_written":False,
            "port":PORT,"phase":"preflight"}
    bench_lock=Path.home()/".cache/flux/bench.lock"
    bench_lock.parent.mkdir(parents=True,exist_ok=True)
    import fcntl
    with bench_lock.open("a+b") as bf:
        fcntl.flock(bf,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with serial_lock(PORT,operation="GP0 experimental MCU flash with exact rollback image"):
            s=safe_open()
            try:
                live=LiveLink(s,timeout=2)
                info=live.info()
                st=live.status()
                if (info["build_id"] is None or info["build_id"].hex()!=BASELINE_BUILD_ID
                    or info["protocol"]!=5 or info["arena"]!=11776
                    or not st["standby_idle"] or st["transmitting"] or
                    st["sleeping"] or st["battery_volts"]<7.8 or
                    any(v["hz"]!=446000000 or v["mode"]!="FM" for v in st["vfos"])):
                    raise RuntimeError(f"Current physical radio failed exact baseline/radio state gate: {info!r} {st!r}")
                result.update(phase="baseline verified",before=st)
                print("BASELINE_VERIFIED",json.dumps(st),flush=True)
                # Test nonmutating SPI sector prior to MCU flash.
                if live.read(0xf000,4096)!=backup[0xf000:0x10000]:
                    raise RuntimeError("Calibration SPI no longer matches latest full snapshot")
                if live.read(BASE,8192)!=backup[BASE:BASE+8192]:
                    raise RuntimeError("KUL2 metadata no longer matches latest full snapshot")
                print("FRESH_SPI_CALIBRATION_AND_KUL2_MATCH",flush=True)
                # Need the standard AIOC serial cable mode to request a clean reset.
                c=Cable(s,lambda *x,**k:print("CABLE",*x,flush=True),timeout=2.5)
                if not c.handshake(CABLE_HANDSHAKE,wait=4.5,gap=0.35):
                    raise RuntimeError("AIOC failed standard cable handshake; MCU unchanged")
                ci=c.info()
                if ci["protocol"]!=5 or ci["arena"]!=11776 or ci["slots"]!=32:
                    raise RuntimeError(f"Cable protocol contradicts live baseline: {ci!r}")
                # AIOC cable INFO from original ROM deliberately omits GNU ID.
                if ci["build_id"] not in (None,bytes.fromhex(BASELINE_BUILD_ID)):
                    raise RuntimeError("Cable INFO contained contradictory build ID")
                print("AIOC_CABLE_MODE_VERIFIED",json.dumps({
                    k:v.hex() if isinstance(v,bytes) else v for k,v in ci.items()}),flush=True)
                # c.call(CMD_END) restarts the stock firmware. Stock bootloader
                # listens for the safe non-writing handshake in its 200ms window.
                c.call(CMD_END)
                time.sleep(.03)
                if not catch_window(s,2.0):
                    raise RuntimeError("Could not catch AIOC stock UPDATE window. "
                                       "Original firmware should boot; NO MCU flash started.")
                result["phase"]="stock bootloader handshake verified"
                print("AIOC_STOCK_UPDATE_HANDSHAKE_PASS",flush=True)
                # *** ONLY HERE does the authorized MCU flash start. ***
                try:
                    result["phase"]="writing experimental MCU firmware"
                    paced_boot_flash(s,image,lambda *x,**k:print("FLASH",*x,flush=True))
                except Exception as exc:
                    print("FLASH_FAILED_TRY_IMMEDIATE_ROLLBACK",repr(exc),flush=True)
                    result["phase"]="experimental bootloader flash failed; rollback attempted"
                    try:
                        paced_boot_flash(s,ROLLBACK.read_bytes(),
                                   lambda *x,**k:print("ROLLBACK",*x,flush=True))
                    except Exception as rb_exc:
                        result["phase"]="rollback failed; operator recovery required"
                        raise RuntimeError("BOTH flash and automatic rollback failed; "
                                           "use Side1+Side2 UPDATE recovery with preserved rollback image") from rb_exc
                    else:
                        result["phase"]="rollback flash sent after experimental flash error"
                        raise RuntimeError("Experimental image flash failed, rollback sent; "
                                           "check physical baseline after reboot") from exc
                print("EXPERIMENTAL_MCU_FLASH_SENT",flush=True)
                result["phase"]="image sent; verifying real boot"
                time.sleep(1.0)
                link,after_info,after=reset_boot_info(s,TARGET_BUILD_ID)
                if after_info["arena"]!=12800:
                    raise RuntimeError("After flash, experimental firmware reports wrong arena")
                # Re-read same user library & factory calibration, read-only.
                if link.read(0xf000,4096)!=backup[0xf000:0x10000]:
                    raise RuntimeError("Postflash calibration sector changed!")
                if link.read(BASE,8192)!=backup[BASE:BASE+8192]:
                    raise RuntimeError("Postflash KUL2 directory changed!")
                now=link.library_directory()
                if now!=directory:
                    raise RuntimeError("Postflash library catalog differs from preflash snapshot")
                if any(v["hz"]!=446000000 for v in after["vfos"]):
                    raise RuntimeError("Postflash stored VFO frequency changed")
                result.update(phase="SUCCESS",after=after,after_info={
                    k:v.hex() if isinstance(v,bytes) else v for k,v in after_info.items()},
                    postflash_calibration_unchanged=True,
                    postflash_kul2_unchanged=True,
                    current_kul2_objects=len(now))
                print("PHYSICAL_POSTFLASH_VERIFIED",json.dumps(result),flush=True)
                return result
            finally:
                if s.is_open:
                    s.dtr=False;s.rts=True;s.close()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--execute",action="store_true")
    ap.add_argument("--dummy-load-confirmed",action="store_true")
    ap.add_argument("--out",type=Path)
    args=ap.parse_args()
    if not (args.execute and args.dummy_load_confirmed):
        print("NO FLASH: pass --execute --dummy-load-confirmed to run the guarded "
              "physical benchmark.",flush=True)
        return
    try:
        result=run()
    except BaseException:
        raise
    else:
        if args.out:
            with args.out.open("x") as f:json.dump(result,f,indent=2)
            print("RESULT_SAVED",args.out,flush=True)

if __name__=="__main__":
    main()
