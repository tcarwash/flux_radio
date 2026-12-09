#!/usr/bin/env python3
"""Read the K6 factory MCU and SPI NOR through the one-page diagnostic.

The command set is deliberately restricted to T/I/F/S. Each response frame
is CRC-checked and each memory address must match exactly. No flash/update/
TX commands are sent. Factory firmware bytes and settings remain private.
"""
from __future__ import annotations
import argparse
import binascii
import hashlib
import json
from pathlib import Path
import os
import serial
import struct
import time

PORT = "/dev/serial/by-id/usb-AIOC_All-In-One-Cable_2bbaa2ec-if04"
DEVICE = "/dev/ttyACM2"
MCU_START = 0x08000000
MCU_BYTES = 0x20000
SPI_BYTES = 0x200000
JEDEC = 0x154020
FRAME_BYTES = 256


def recv_n(serial_port, n: int) -> bytes:
    out = bytearray()
    deadline = time.monotonic() + 4.0
    while len(out) < n:
        if time.monotonic() > deadline:
            raise TimeoutError(f"short diagnostic response: {len(out)}/{n}")
        out.extend(serial_port.read(n - len(out)))
    return bytes(out)


def recv_frame(s):
    assert recv_n(s, 2) == b"\xa5\x5a", "bad response sync"
    head = recv_n(s, 7)
    kind, addr, size = struct.unpack("<cIH", head)
    if size > FRAME_BYTES:
        raise ValueError("oversized diagnostic frame")
    blob = recv_n(s, size + 2)
    if binascii.crc_hqx(head + blob[:-2], 0) != int.from_bytes(blob[-2:], "big"):
        raise ValueError(f"bad response CRC at {addr:#x}")
    return kind, addr, blob[:-2]


def query(s, kind):
    s.write(kind)
    s.flush()
    return recv_frame(s)


def expect_end(s, command):
    t, addr, data = recv_frame(s)
    if (t, addr, data) != (b"E", command[0], b""):
        raise ValueError(f"wrong diagnostic terminator: {t} {addr:#x}")


def identify(s):
    t, addr, banner = query(s, b"T")
    if t != b"B" or banner != b"flux k6 dumper 1":
        raise ValueError(f"not our K6 diagnostic: {t!r}/{banner!r}")
    t, jedec, data = recv_frame(s)
    if t != b"J" or data or jedec != JEDEC:
        raise ValueError(f"unexpected SPI NOR ID {jedec:#x}")
    expect_end(s, b"T")
    chips = []
    for _ in range(3):
        t, chip, data = query(s, b"I")
        if t != b"I" or data:
            raise ValueError("missing RF identity")
        chips.append(chip)
        expect_end(s, b"I")
    if len(set(chips)) != 1 or chips[0] not in (0x4819, 0x4829):
        raise ValueError(f"unstable or unknown RF identity: {chips}")
    return {"banner": banner.decode(), "rf_id": f"0x{chips[0]:04X}", "spi_jedec": f"0x{jedec:06X}"}


def dump_region(s, command, start, total, destination):
    started = time.monotonic()
    h = hashlib.sha256()
    address = start
    s.write(command)
    s.flush()
    with destination.open("xb", buffering=0) as out:
        os.chmod(destination, 0o600)
        if command == b"S":
            typ, jedec, data = recv_frame(s)
            if typ != b"J" or jedec != JEDEC or data:
                raise ValueError("SPI flash changed since identity check")
        while address < start + total:
            kind, addr, data = recv_frame(s)
            if kind != command or addr != address or not data:
                raise ValueError(f"unexpected block {kind!r} at {addr:#x}, expected {address:#x}")
            if len(data) > (start + total - address):
                raise ValueError("region overrun")
            out.write(data)
            h.update(data)
            address += len(data)
            if (address-start) % 0x40000 == 0 or address == start+total:
                print(f"{command.decode()}: {address-start}/{total} bytes", flush=True)
        expect_end(s, command)
    return {"bytes": address-start, "sha256": h.hexdigest(), "elapsed_s": round(time.monotonic()-started, 2)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", default=PORT)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--passes", type=int, default=2, choices=(1, 2))
    ap.add_argument("--no-spi", action="store_true", help="MCU internal flash only")
    args = ap.parse_args()
    if args.port != PORT or os.path.realpath(args.port) != DEVICE:
        raise SystemExit("refusing unspecified AIOC or device")
    if args.out.exists():
        raise SystemExit("refusing to overwrite existing backup directory")
    args.out.mkdir(parents=True, mode=0o700)
    manifest = {"device": "K6 V0.22 orange, AIOC spare", "port": args.port,
                "writes_to_flash": False, "passes": [], "complete": False}
    s = serial.Serial(port=None, baudrate=115200, timeout=0.05,
                      write_timeout=1, exclusive=True, rtscts=False, dsrdtr=False)
    s.dtr = False
    s.rts = False
    s.port = args.port
    with s:
        time.sleep(0.2)
        s.reset_input_buffer()
        manifest["identity"] = identify(s)
        print("Confirmed", manifest["identity"], flush=True)
        for index in range(args.passes):
            k = index + 1
            row = {"pass": k}
            row["mcu"] = dump_region(s, b"F", MCU_START, MCU_BYTES, args.out / f"mcu-{k}.bin")
            if not args.no_spi:
                row["spi"] = dump_region(s, b"S", 0, SPI_BYTES, args.out / f"spi-{k}.bin")
            manifest["passes"].append(row)
            (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        if args.passes == 2:
            assert manifest["passes"][0]["mcu"]["sha256"] == manifest["passes"][1]["mcu"]["sha256"]
            if not args.no_spi:
                assert manifest["passes"][0]["spi"]["sha256"] == manifest["passes"][1]["spi"]["sha256"]
        manifest["complete"] = True
        (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        print("VERIFIED", json.dumps(manifest), flush=True)


if __name__ == "__main__":
    main()
