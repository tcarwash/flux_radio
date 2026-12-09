#!/usr/bin/env python3
"""Locked stock-preserving full-Flux FD6818 (0x4819) bench updater; DRY RUN by default.

This targets only the orange K6's spare AIOC serial identity. It checks
permanent factory MCU/NOR backups and full-Flux image policy before opening
any device. It never enters bootloader from running firmware, never touches
the UV-21 or FD6818B K6, and cannot install an image with NOR writes or TX.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import time

import serial
from k6_boot_paced import APP_BASE, DEVICE, PORT, frame, read_ack, send_paced
from k6_fd6818_bench_flash import check_backups
from flux_k6_fd6818_full import OUT, LIMIT
from k6_flash_policy import flash_bytes

# Preserve the original immutable bench candidate: compiling another feature
# pack must never silently change which image a flash command installs.
CANDIDATE = OUT / "candidates/fm-hidden-98764"
IMAGE = CANDIDATE / "flux-fd6818.bin"

EXPECTED_SHA = "253d9fd70858440bbb89acd25f7a207ce507bd8c2f7b4f2acd6e383e64bd8772"
EXPECTED_BYTES = 98_764
PAGE_BYTES = 1024
EXPECTED_PAGES = 97
BACKUP_ROOT = Path.home() / "radio-backups/k6-orange-v022/firmware-full-20261208-1852"
LOG_DIR = BACKUP_ROOT / "full-flux-broadcast-fm-hidden"


def prepare():
    if IMAGE.is_symlink() or (CANDIDATE / "full-build-receipt.json").is_symlink():
        raise ValueError("refusing symlinked image/receipt")
    image=IMAGE.read_bytes()
    if len(image) != EXPECTED_BYTES or hashlib.sha256(image).hexdigest() != EXPECTED_SHA:
        raise ValueError("the tested full Flux binary changed; refusing flash")
    receipt=json.loads((CANDIDATE / "full-build-receipt.json").read_text())
    linked=flash_bytes((CANDIDATE / "size.txt").read_text())
    if linked!=len(image) or linked>LIMIT or receipt.get("image_bytes")!=len(image) or receipt.get("image_sha256")!=EXPECTED_SHA:
        raise ValueError("archived full-Flux candidate receipt/sections mismatch")
    if (receipt.get("target") != "k6-fd6818"
        or receipt.get("source_pin") != "c3aeb17aec0fd09dccf931b52f6c7d5dbf72e7ac"
        or receipt.get("module_api_level") != 23
        or receipt.get("hardware_flash_allowed") is not False
        or receipt.get("tx_allowed") is not False
        or receipt.get("external_nor_writes_allowed") is not False
        or receipt.get("stock_formatting_allowed") is not False):
        raise ValueError("unsupported full-Flux image or unsafe policy flags")
    # Verify physical identity from earlier read-only dump; do not trust just
    # a serial port name or a firmware model string.
    check_backups()
    stack, reset = struct.unpack_from("<II", image)
    if not (0x20001028 <= stack <= 0x20006000 and reset & 1
            and APP_BASE <= (reset & ~1) < APP_BASE + 1024):
        raise ValueError("invalid original K6 application vectors")
    pages=(len(image) + PAGE_BYTES - 1)//PAGE_BYTES
    if pages != EXPECTED_PAGES or pages > 120:
        raise ValueError("unexpected bootloader page count/capacity")
    frames=[]
    for index in range(pages):
        page=image[index*PAGE_BYTES:(index+1)*PAGE_BYTES].ljust(PAGE_BYTES,b"\x00")
        request=frame(3,index,page)
        if len(request)!=1032 or request[2]!=index:
            raise ValueError("bad K6 bootloader package frame")
        frames.append(request)
    return image,frames,receipt


def transfer(port, pages, after_seconds=5, *, bootloader_authenticated=False):
    # If using the actual running-radio-to-bootloader 0x42 handshake, do NOT
    # wait here; the bootloader transition is time-sensitive. The caller must
    # pass True only immediately after a CRC-valid 0x42 bootloader response.
    # Otherwise keep the conservative passive running-radio guard unchanged.
    if not bootloader_authenticated:
        time.sleep(.25)
        passive=port.read(512)
        if passive:
            raise RuntimeError("orange K6 still running (not in UPDATE mode); no flash commands sent: " + repr(passive[:90]))
    for cmd,data in ((1,b"BOOTLOADER"),(4,bytes([len(pages)]))):
        request=frame(cmd,0,data)
        if port.write(request)!=len(request):
            raise IOError("short K6 bootloader control command")
        port.flush()
        read_ack(port,cmd)
        print(f"ACK control 0x{cmd:02x}",flush=True)
    for index,request in enumerate(pages):
        send_paced(port,request)
        read_ack(port,3)
        if index==0 or (index+1)%10==0 or index+1==len(pages):
            print(f"ACK page {index+1}/{len(pages)}",flush=True)
    end=frame(0x45)
    if port.write(end)!=len(end):
        raise IOError("short END control command")
    port.flush()
    deadline=time.monotonic()+after_seconds
    uart=bytearray()
    while time.monotonic()<deadline:
        uart.extend(port.read(512))
    return bytes(uart)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--flash",action="store_true",help="send firmware to original FD6818 K6")
    p.add_argument("--accept-application-overwrite",action="store_true",help="confirm destructive application update")
    p.add_argument("--port",default=PORT)
    args=p.parse_args()
    image,pages,receipt=prepare()
    print("Full Flux FD6818 original, 0x4819 only",flush=True)
    print(f"{len(image):,} bytes, {len(pages)} × 1 KiB bootloader packages",flush=True)
    print(f"SHA256 {EXPECTED_SHA}",flush=True)
    print("Verified 2× MCU and 2× SPI factory captures; NOR read-only; TX locked out",flush=True)
    if args.port!=PORT or os.path.realpath(args.port)!=DEVICE:
        raise SystemExit("wrong serial identity; refusing to open radio")
    if not args.flash:
        print("DRY RUN: no serial device opened and no flash commands sent",flush=True)
        return
    if not args.accept_application_overwrite:
        raise SystemExit("requires --accept-application-overwrite")
    s=serial.Serial(port=None,baudrate=115200,timeout=.04,write_timeout=2,
                    exclusive=True,rtscts=False,dsrdtr=False)
    s.dtr=False
    s.rts=False
    s.port=args.port
    with s:
        uart=transfer(s,pages)
    LOG_DIR.mkdir(exist_ok=True,mode=0o700)
    os.chmod(LOG_DIR,0o700)
    transcript=LOG_DIR/"post-end.bin"
    transcript.write_bytes(uart)
    os.chmod(transcript,0o600)
    booted=b"K6 LCD hook registered" in uart
    evidence={"image_sha256":EXPECTED_SHA,"image_bytes":len(image),
              "acknowledged_pages":len(pages),"nor_writes_enabled":False,
              "tx_enabled":False,"post_end_uart_bytes":len(uart),
              "known_full_host_startup_banner":booted,
              "port":PORT,"physical_screen_verified":False,
              "physical_spi_integrity_after_flash_verified":False}
    (LOG_DIR/"receipt.json").write_text(json.dumps(evidence,indent=2)+"\n")
    print("POST-END UART:",repr(uart[:500]),flush=True)
    print("Full-host startup banner detected:",booted,flush=True)
    if not booted:
        raise RuntimeError("all pages ACKed but full-host UART startup not confirmed")

if __name__=="__main__":
    main()
