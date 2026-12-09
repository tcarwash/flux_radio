#!/usr/bin/env python3
"""Single-page K6 research flasher with pacing for the spare AIOC serial bridge.

Read-only dry run unless both --flash and --accept-stock-page-loss are given.
This is NOT a general production updater; it intentionally rejects other
ports, multi-page images, unexpected app reset vectors and SHA mismatch.
"""
from __future__ import annotations
import argparse
import binascii
import hashlib
import os
from pathlib import Path
import serial
import struct
import time

PORT = "/dev/serial/by-id/usb-AIOC_All-In-One-Cable_2bbaa2ec-if04"
DEVICE = "/dev/ttyACM2"
APP_BASE = 0x08002000
APP_END = 0x08020000
CHUNK = 32
GAP_S = 0.0005
ACK = 6


def frame(cmd, arg=0, payload=b""):
    body = struct.pack(">BBH", cmd, arg, len(payload)) + payload
    return b"\xaa" + body + struct.pack(">H", binascii.crc_hqx(body, 0)) + b"\xef"


def validate(image, sha256):
    if len(image) < 16 or len(image) > 1024:
        raise ValueError("this research flasher supports exactly one K6 package")
    if hashlib.sha256(image).hexdigest() != sha256.lower():
        raise ValueError("image sha256 mismatch")
    stack, reset = struct.unpack_from("<II", image)
    if not (0x20001028 <= stack <= 0x20006000 and
            reset & 1 and APP_BASE <= (reset & ~1) < APP_BASE + len(image)):
        raise ValueError("invalid K6 app vectors or wrong application base")
    return image.ljust(1024, b"\0")


def send_paced(port, data, sleep=time.sleep):
    for i in range(0, len(data), CHUNK):
        block = data[i:i+CHUNK]
        if port.write(block) != len(block):
            raise IOError("short serial write")
        if i + CHUNK < len(data):
            sleep(GAP_S)
    port.flush()


def read_ack(port, cmd):
    deadline = time.monotonic()+2.0
    b = bytearray()
    while len(b) < 8 and time.monotonic() < deadline:
        b.extend(port.read(8-len(b)))
    if len(b) != 8 or b[0] != 0xAA or b[-1] != 0xEF or b[1] != cmd or b[3:5] != b"\0\0" or binascii.crc_hqx(b[1:5],0) != int.from_bytes(b[5:7], "big"):
        raise IOError(f"unrecognized bootloader response {b.hex()}")
    if b[2] != ACK:
        raise IOError(f"bootloader rejected command {cmd:#x} with {b[2]:#x}")
    return bytes(b)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--image", type=Path, required=True)
    ap.add_argument("--sha256", required=True)
    ap.add_argument("--port", default=PORT)
    ap.add_argument("--flash", action="store_true", help="enable physical write, otherwise dry run")
    ap.add_argument("--accept-stock-page-loss", action="store_true",
                    help="required additionally to --flash: destroys at least page zero")
    args = ap.parse_args()
    image = args.image.read_bytes()
    page = validate(image, args.sha256)
    print(f"K6 app 0x{APP_BASE:08X}: {len(image)} bytes, one 1024-byte package")
    print(f"SHA256: {args.sha256}")
    if not args.flash:
        print("DRY RUN: no serial port opened or firmware written")
        return
    if not args.accept_stock_page_loss:
        raise SystemExit("refusing flash without --accept-stock-page-loss")
    if args.port != PORT or os.path.realpath(args.port) != DEVICE:
        raise SystemExit("refusing unknown serial port or radio")
    port = serial.Serial(port=None, baudrate=115200, timeout=.03, write_timeout=2,
                         exclusive=True, rtscts=False, dsrdtr=False)
    port.dtr = False
    port.rts = False
    port.port = args.port
    with port:
        time.sleep(.15)
        if port.read(64):
            raise SystemExit("unexpected data: no flash attempted")
        for c, payload in ((1,b"BOOTLOADER"),(4,b"\x01")):
            port.write(frame(c,0,payload))
            port.flush()
            read_ack(port,c)
            print(f"ACK {c:#x}")
        send_paced(port, frame(3,0,page))
        read_ack(port,3)
        print("ACK 0x03 — application page written")
        port.write(frame(0x45))
        port.flush()
        try:
            read_ack(port,0x45)
        except IOError as exc:
            print("End reply not isolated; firmware may already be starting:", exc)
        print("END sent — inspect diagnostic banner before further writes")


if __name__ == "__main__":
    main()
