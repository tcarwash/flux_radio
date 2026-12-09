#!/usr/bin/env python3
"""Opt-in, backup-gated FD6818B SURF FIX trial in a vacant KUL2 slot.

Never touches the original SURF slot 0. A complete SPI backup, repeat
calibration evidence, specific observed firmware build, cable identity
and full before/after object-integrity checks are required. Dry-run is
the default. Serial writes are limited to the standard module upload
API: no core flash, transmitter, bootloader or calibration writes.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
AIOC_B_SERIAL = "e6af84bd"
BANK_START = 0x110000
BANK_END = 0x190000
CHIP_BYTES = 0x200000
ALLOWED_TRIAL_SLOTS = (27, 28, 29, 30)
IMAGE_NAME = "SURF FIX"
# The live reference build reserves a separate LCD callback stack. The
# physical module arena is not all available for image + scratch.
LIVE_REFERENCE_BUILD = "773cac6cbea9e419"
LIVE_ARENA_BYTES = 11776
LIVE_LCD_RESERVE_BYTES = 1040
SURF_STATE_BYTES = 1500
SURF_PEAK_BYTES = 8


def runtime_budget(code_bytes: int) -> dict:
    """Conservative resource model for the observed live B-chip firmware."""
    if type(code_bytes) is not int or code_bytes <= 0:
        raise ValueError("invalid SURF code size")
    image_aligned = (code_bytes + 24 + 3) & ~3
    scratch = max(0, LIVE_ARENA_BYTES - LIVE_LCD_RESERVE_BYTES - image_aligned)
    peaks = min(128, max(0, scratch - SURF_STATE_BYTES) // SURF_PEAK_BYTES)
    return dict(arena_bytes=LIVE_ARENA_BYTES, image_aligned_bytes=image_aligned,
                reserved_bytes=LIVE_LCD_RESERVE_BYTES, scratch_bytes=scratch,
                state_bytes=SURF_STATE_BYTES, peak_capacity=peaks,
                state_fits=scratch >= SURF_STATE_BYTES,
                functional_budget_ok=peaks > 0)


def require_runtime_budget(code_bytes: int) -> dict:
    budget = runtime_budget(code_bytes)
    if not budget["functional_budget_ok"]:
        raise ValueError(f"SURF runtime scratch budget insufficient: {budget}; "
                         "do not install a module that cannot retain peaks")
    return budget


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_trial() -> tuple[bytes, int]:
    from modem import k6mod
    source = ROOT / "c/k6/mod/surf.c"
    if not source.is_file():
        raise RuntimeError("K6 SURF source missing")
    # Use exactly the shared K6 SURF code and all its unchanged RX
    # behavior. Only the launcher label differs from the release build.
    text = ("#define K6_MODULE_LEVEL 16\n"
            "#define K6_MODULE_OPT z\n"
            '#define K6_NAME "SURF FIX"\n'
            f'#include "{source}"\n'
            f'_Static_assert(sizeof(sf_t) == {SURF_STATE_BYTES}, "update scratch model");\n'
            f'_Static_assert(sizeof(pm_t) == {SURF_PEAK_BYTES}, "update peak model");\n')
    with tempfile.TemporaryDirectory(prefix="flux-surf-trial-") as tmp:
        wrapper = Path(tmp) / "surf_fix_trial.c"
        wrapper.write_text(text)
        code, entry = k6mod.build(str(wrapper))
    if (entry & 1 or entry >= len(code)
            or b"SURF FIX\0" not in code
            or not 0 < len(code) + 24 < 11776):
        raise RuntimeError("invalid K6 SURF trial image")
    return code, entry


def original_objects(data: bytes) -> dict[int, bytes]:
    from k6_user_store_migrate import locations
    if len(data) != 512 * 1024:
        raise ValueError("K6 library dump must be complete 512 KiB")
    directory = locations(data)
    return {slot: data[off:off+length]
            for slot, (off, length) in directory.items()}


def verified_backup(backup: Path, expected_build: str) -> bytes:
    if not backup.is_file() or backup.stat().st_size != CHIP_BYTES:
        raise ValueError("missing complete 2 MiB K6 backup")
    receipt = backup.with_name("full-spi-receipt.json")
    metadata = json.loads(receipt.read_text())
    contents = backup.read_bytes()
    if (metadata.get("radio") != "K6 FD6818B"
            or metadata.get("cable_serial") != AIOC_B_SERIAL
            or metadata.get("radio_build_id") != expected_build
            or metadata.get("sha256") != sha(contents)
            or not metadata.get("calibration_second_pass_identical")
            or not metadata.get("kul2_second_pass_identical")
            or metadata.get("radio_writes") is not False):
        raise ValueError("unverified B-chip backup identity or repeat-read evidence")
    return contents


def check_target(port: str, expected_build: str, slot: int) -> None:
    import re
    if (not re.fullmatch(r"/dev/serial/by-id/usb-AIOC_All-In-One-Cable_"
                         + AIOC_B_SERIAL + r"-if04", port)
            or not re.fullmatch(r"[0-9a-f]{16}", expected_build)
            or slot not in ALLOWED_TRIAL_SLOTS):
        raise ValueError("expected the verified B-chip AIOC, build ID and vacant trial slot")


def live_trial(port: str, expected_build: str, backup: Path,
               slot: int, report: Path) -> dict:
    import serial
    from modem import k6mod
    from k6_install import Cable, CABLE_HANDSHAKE, Serials
    from k6_port_lock import serial_lock
    from k6_user_store_restore import persist
    check_target(port, expected_build, slot)
    if report.exists():
        raise ValueError("trial report exists; refusing replacement")
    before = verified_backup(backup, expected_build)
    previous = original_objects(before[BANK_START:BANK_END])
    if 0 not in previous or slot in previous:
        raise ValueError("original SURF absent or canary slot occupied in backup")
    if b"SURF" not in previous[0]:
        raise ValueError("original slot 0 does not look like SURF")
    code, entry = build_trial()
    if expected_build != LIVE_REFERENCE_BUILD:
        raise ValueError("no verified runtime scratch model for this firmware build")
    require_runtime_budget(len(code))
    serial = serial.Serial(port=None, baudrate=115200, timeout=.01,
                           write_timeout=2)
    serial.port = port
    serial.rts = False
    serial.dtr = False
    with serial_lock(port):
        serial.open()
        try:
            c = Cable(serial, log=lambda *a, **k: print(*a, flush=True))
            if not c.handshake(CABLE_HANDSHAKE, wait=3, gap=.3):
                raise RuntimeError("no B-chip Flux cable session")
            info, caps = c.info(), c.capabilities()
            if (info["protocol"] != 5 or info["slots"] != 32
                    or info["arena"] != 11776
                    or caps["build_id"] != expected_build
                    or not caps["module_loader"] or not caps["scanner"]
                    or caps["module_api_max"] < 16 or not caps["cable_only"]):
                raise RuntimeError("live B-chip does not match verified cable-only profile")
            # Current full bank MUST match the immutable preflight backup.
            print("Verifying current 512 KiB bank matches backup...", flush=True)
            current_bank = c.read(BANK_START, BANK_END-BANK_START)
            if current_bank != before[BANK_START:BANK_END]:
                raise RuntimeError("K6 library changed since backup: STOP before writing")
            if (c.library_read(0, len(previous[0])) != previous[0]
                    or c.slot_head(0)[1] != "SURF"
                    or c.slot_head(slot) is not None
                    or c.library_read(slot, 16*1024) != b"\xff" * (16*1024)):
                raise RuntimeError("original module altered or canary slot not completely vacant")
            # We do not upload any code to RAM for direct execution; only a
            # LIB_FLAG module to an empty slot is requested.
            watermark = c.serial_watermark()
            stamps = Serials(); stamps.advance_after(watermark)
            serial_id = stamps.next()
            image = k6mod.image(code, entry, serial_id, None, level=16, lib=slot)
            print(f"Installing RX-only {IMAGE_NAME}: slot {slot}, "
                  f"{len(image)} bytes (old SURF slot 0 retained)", flush=True)
            r, have, count, put = c.send_image(image, serial_id & 0xff)
            if r != 3 or put != len(image):
                raise RuntimeError(f"K6 module upload refused: r={r} "
                                   f"accepted={have}/{count} put={put}")
            if c.library_read(slot, len(image)) != image:
                raise RuntimeError("new SURF canary readback mismatch")
            if c.slot_head(slot)[1] != IMAGE_NAME:
                raise RuntimeError("installed SURF canary label mismatch")
            # Verify all previously installed 28 KUL2 objects byte-for-byte
            # after the directory allocator has committed the new entry.
            after_bank = c.read(BANK_START, BANK_END-BANK_START)
            after = original_objects(after_bank)
            if (set(after) != set(previous) | {slot}
                    or any(after.get(n) != payload
                           for n, payload in previous.items())
                    or after[slot] != image):
                raise RuntimeError("another installed module changed: radio needs restoration")
            cal = c.read(0xf000, 4096)
            if cal != before[0xf000:0x10000]:
                raise RuntimeError("radio calibration changed: STOP")
            result = {
                "schema": 1,
                "utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "radio": "K6 FD6818B",
                "cable": port,
                "old_firmware_build": caps["build_id"],
                "trial_slot": slot,
                "old_surf_slot": 0,
                "old_surf_preserved": True,
                "new_module": IMAGE_NAME,
                "module_api": 16,
                "module_code_sha256": sha(code),
                "module_code_bytes": len(code),
                "installed_image_bytes": len(image),
                "installed_image_sha256": sha(image),
                "verified_prior_objects": len(previous),
                "pre_bank_sha256": sha(current_bank),
                "post_bank_sha256": sha(after_bank),
                "calibration_preserved": True,
                "firmware_flashing": False,
                "transmission": False,
                "source": "Flux K6 cable-only KUL2 module upload/readback",
                "on_radio_execution_verified": False,
            }
            persist(report, (json.dumps(result, indent=2) + "\n").encode())
            report.chmod(0o600)
            print(f"Verified {len(previous)} unchanged pre-existing objects "
                  f"+ new slot {slot}; calibration unchanged.", flush=True)
            print(f"Report: {report}", flush=True)
            # Only after successful full verification do we deliberately
            # end cable session to refresh the on-device app list.
            c.end()
            print("Cable session ended; firmware may restart to refresh menu.", flush=True)
            return result
        finally:
            serial.close()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply", action="store_true",
                   help="allow one CRC32 cable-only module install, with strict preflight")
    p.add_argument("--port", help="full verified B-chip /dev/serial/by-id/... path")
    p.add_argument("--radio-build-id", help="the B-chip live capability record build ID")
    p.add_argument("--backup", type=Path, help="verified full-SPI backup")
    p.add_argument("--slot", type=int, default=27)
    p.add_argument("--report", type=Path, help="new report (will not overwrite)")
    args = p.parse_args(argv)
    try:
        code, entry = build_trial()
        print(f"Dry-run candidate: SURF FIX {len(code)} bytes, API16, "
              f"entry {entry}, SHA-256 {sha(code)}")
        budget = runtime_budget(len(code))
        print("Live-reference runtime budget:", json.dumps(budget, sort_keys=True))
        if not budget["functional_budget_ok"]:
            print("BLOCKED: image fits the loader, but its runtime scratch budget does not.")
        if not args.apply:
            print("NO radio opened or written; --apply and explicit verified "
                  "radio fields required for physical trial.")
            return 0
        if not all((args.port, args.radio_build_id, args.backup, args.report)):
            p.error("--apply requires --port, --radio-build-id, --backup, --report")
        live_trial(args.port, args.radio_build_id, args.backup,
                   args.slot, args.report)
    except (RuntimeError, ValueError, OSError) as exc:
        p.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
