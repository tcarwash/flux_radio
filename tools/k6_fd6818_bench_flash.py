#!/usr/bin/env python3
"""Bench-only original-chip K6 RX+LCD bring-up through the spare AIOC.

Never operates on the UV-21/other K6. Needs explicit --flash and
--accept-application-overwrite. Validates the exact tested binary SHA,
private two-pass MCU/NOR backups and port identity before opening UART.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import serial
import struct
import time

from k6_boot_paced import frame, send_paced, read_ack, PORT, DEVICE, APP_BASE

ROOT = Path(__file__).resolve().parents[1]
IMAGE = ROOT / "radios/k6/fd6818/build/flux-k6-fd6818-rx-only.bin"
RECEIPT = IMAGE.parent / "build-receipt.json"
BACKUPS = Path.home() / "radio-backups/k6-orange-v022/firmware-full-20261208-1852"
APP_BYTES = 12760
EXPECTED_SHA = "9d3cf628bf8b7f68720ba61f61ca09dfb3484f28781365551352a7ac7e473d7c"
PKT_SIZE = 1024
EXPECTED_PACKAGES = 13


def verified_image():
    if IMAGE.is_symlink() or RECEIPT.is_symlink():
        raise ValueError("refusing symlinked firmware or receipt")
    image = IMAGE.read_bytes()
    receipt = json.loads(RECEIPT.read_text())
    if len(image) != APP_BYTES or hashlib.sha256(image).hexdigest() != EXPECTED_SHA:
        raise ValueError("unrecognized or changed bench image; rebuild and independently validate")
    if (receipt.get("target") != "k6-fd6818"
            or receipt.get("kind") != "RX-only LCD no-storage no-TX research"
            or receipt.get("source_commit") != "edf3b98c3528f909b0e0f4dda80142a70c194ff0"
            or receipt.get("image_bytes") != APP_BYTES
            or receipt.get("image_sha256") != EXPECTED_SHA
            or receipt.get("flash_allowed") is not False):
        raise ValueError("unrecognized build receipt")
    stack, reset = struct.unpack_from("<II", image)
    if not (0x20001028 <= stack <= 0x20006000
            and reset & 1 and APP_BASE <= (reset & ~1) < APP_BASE + 1024):
        raise ValueError("unexpected KD32F328 application vectors")
    return image


def check_backups():
    manifest = json.loads((BACKUPS / "manifest.json").read_text())
    if not manifest.get("complete") or len(manifest["passes"]) != 2:
        raise ValueError("verified full backups required")
    if manifest.get("identity", {}).get("rf_id") != "0x4819":
        raise ValueError("no verified 0x4819 original K6 identification")
    for kind, n in (("mcu", 131072), ("spi", 2097152)):
        verified = manifest["passes"][0][kind]["sha256"]
        for i in (1, 2):
            p = BACKUPS / f"{kind}-{i}.bin"
            if p.stat().st_size != n or hashlib.sha256(p.read_bytes()).hexdigest() != verified:
                raise ValueError(f"backup changed since capture: {p}")
    return True


def pages(image):
    n = (len(image) + PKT_SIZE - 1) // PKT_SIZE
    if n != EXPECTED_PACKAGES:
        raise ValueError("this bench protocol expects exactly thirteen packages")
    result = []
    for seq in range(n):
        page = image[seq * PKT_SIZE:(seq + 1) * PKT_SIZE].ljust(PKT_SIZE, b"\x00")
        f = frame(3, seq, page)
        if len(f) != 1032:
            raise ValueError("invalid bootloader frame size")
        result.append((seq, f))
    return result


def collect_after_end(port, seconds=3):
    deadline = time.monotonic() + seconds
    out = bytearray()
    while time.monotonic() < deadline:
        chunk = port.read(4096)
        if chunk:
            out.extend(chunk)
    return bytes(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--flash", action="store_true", help="actually transfer to the orange K6")
    ap.add_argument("--accept-application-overwrite", action="store_true",
                    help="acknowledge overwriting thirteen first pages of factory application")
    ap.add_argument("--port", default=PORT)
    args = ap.parse_args()
    image = verified_image()
    check_backups()
    package_frames = pages(image)
    if args.port != PORT or os.path.realpath(args.port) != DEVICE:
        raise SystemExit("refusing any other port / other radio")
    print(f"Verified original FD6818 K6 RX+LCD {len(image)} bytes", flush=True)
    print(f"SHA256: {EXPECTED_SHA}; thirteen 1KiB packages at app 0x08002000", flush=True)
    print("Verified full backup: two identical 128KiB MCU + two identical 2MiB NOR", flush=True)
    if not args.flash:
        print("DRY RUN: radio NOT opened, no writes", flush=True)
        return
    if not args.accept_application_overwrite:
        raise SystemExit("requires --accept-application-overwrite")
    s = serial.Serial(port=None, baudrate=115200, timeout=0.03,
                      write_timeout=2, exclusive=True, rtscts=False, dsrdtr=False)
    s.dtr = False
    s.rts = False
    s.port = args.port
    with s:
        time.sleep(0.15)
        passive = s.read(256)
        if passive:
            raise RuntimeError("unexpected running-firmware traffic; no update attempted")
        for cmd, payload in ((1, b"BOOTLOADER"), (4, bytes([EXPECTED_PACKAGES]))):
            pkt = frame(cmd, 0, payload)
            if s.write(pkt) != len(pkt):
                raise IOError("short control write")
            s.flush()
            read_ack(s, cmd)
            print(f"ACK 0x{cmd:02x}", flush=True)
        for seq, data in package_frames:
            send_paced(s, data)
            read_ack(s, 3)
            print(f"ACK page {seq + 1}/{EXPECTED_PACKAGES} (index {seq})", flush=True)
        payload = frame(0x45)
        if s.write(payload) != len(payload):
            raise IOError("short end write")
        s.flush()
        observed = collect_after_end(s)
        print(f"Post-END raw bytes: {len(observed)}", flush=True)
        # Keep a private hardware transcript with the image identity.
        target_dir = BACKUPS / "rx-only-lcd-first-flash"
        target_dir.mkdir(exist_ok=True, mode=0o700)
        (target_dir / "post-end.bin").write_bytes(observed)
        os.chmod(target_dir / "post-end.bin", 0o600)
        print("POST-END ASCII:", observed.decode("ascii", errors="replace")[:2000], flush=True)
        booted = (b"FLUX K6 FD6818 RX LCD" in observed
                  and b"LCD INIT" in observed
                  and b"LCD DRAW INITIAL" in observed
                  and b"CHIP 4819" in observed
                  and b"RX START 162550000" in observed
                  and b"RX 162550000 " in observed)
        (target_dir / "receipt.json").write_text(json.dumps({
            "image_sha256": EXPECTED_SHA, "image_bytes": len(image),
            "acknowledged_packages": EXPECTED_PACKAGES,
            "serial_telemetry_booted": booted,
            "lcd_spi_bench_verified": False,
            "image_excludes_nor_write_code": True,
            "nor_post_flash_readback_verified": False,
            "separate_radio": "orange K6 V0.22 FD6818 on spare AIOC"
        }, indent=2) + "\n")
        print(f"PHYSICAL RX + LCD INIT TELEMETRY CONFIRMED: {booted}", flush=True)
        if not booted:
            raise RuntimeError("all application pages acknowledged; serial RX telemetry not confirmed")


if __name__ == "__main__":
    main()
