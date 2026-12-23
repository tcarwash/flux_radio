#!/usr/bin/env python3
"""Reclaim leftover pre-Flux data from a packed (KUL2) user library.

Migrating a raw library with preserve_opaque keeps every non-erased slot it cannot
type as an exact 16 KiB object. On radios that came from stock firmware these are
the factory voice-prompt audio (4-bit IMA ADPCM) that ran past 0x110000; Flux
never reads them. This tool removes only objects that are all of:

* a library slot ID (0-31), exactly 16 KiB, and not erased;
* without any Flux object magic ("K6..."), so no module, page, deck or theme;
* positively audio-like: decoded as IMA ADPCM its sample-to-sample steps are far
  smaller than its spread (real audio ~0.2, random bytes ~1.0).

Every other object is kept byte-for-byte. Applying first saves the original bank,
the new bank and a pending recovery journal (the same format pack installs use),
then rewrites the bank with the firmware's verified cable restore, which publishes
the directory last. An interrupted run can be resumed with --recover.
"""
import hashlib, json, math, statistics
from pathlib import Path

from k6_user_store_migrate import BASE, END, compact, locations, objects, usage
from k6_user_store_restore import BACKUP_DIR, complete, load_recovery, persist, restore

LEFTOVER_BYTES = 16384
AUDIO_ROUGHNESS_MAX = 0.5

_INDEX = (-1, -1, -1, -1, 2, 4, 6, 8) * 2
_STEP = (7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73,
         80, 88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494,
         544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499,
         2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487,
         12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767)   # IMA ADPCM steps


def adpcm_roughness(blob):
    """Mean |step| / spread of the blob decoded as 4-bit IMA ADPCM (12-bit clamp)."""
    pred, index, out = 0, 0, []
    for byte in blob:
        for nib in (byte & 15, byte >> 4):
            step = _STEP[index]
            diff = step >> 3
            if nib & 4: diff += step
            if nib & 2: diff += step >> 1
            if nib & 1: diff += step >> 2
            pred = max(-2048, min(2047, pred - diff if nib & 8 else pred + diff))
            index = max(0, min(88, index + _INDEX[nib]))
            out.append(pred)
    spread = statistics.pstdev(out)
    if not spread:
        return math.inf
    return statistics.mean(abs(b - a) for a, b in zip(out, out[1:])) / spread


def is_leftover(obj_id, blob):
    return (0 <= obj_id < 32 and len(blob) == LEFTOVER_BYTES and not blob.startswith(b"K6")
            and blob != b"\xff" * LEFTOVER_BYTES and adpcm_roughness(blob) < AUDIO_ROUGHNESS_MAX)


def plan(bank):
    """(leftover IDs, cleaned bank, usage before, usage after) for a validated KUL2 bank."""
    directory = locations(bank)
    entries = objects(bank)
    drop = sorted(i for i, blob in entries.items() if is_leftover(i, blob))
    keep = {i: blob for i, blob in entries.items() if i not in drop}
    new, _ = compact(keep)
    if objects(new) != keep:
        raise ValueError("compaction changed a kept object; refusing")
    return drop, new, usage(directory), usage(locations(new))


def _save(directory, build, port, original, new, calibration):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    stem = "flux-library-cleanup-" + hashlib.sha256(original).hexdigest()[:12]
    raw, packed, journal = (directory / f"{stem}{ext}" for ext in (".spi", ".kul2", ".json"))
    persist(raw, original)
    persist(packed, new)
    record = {"version": 1, "build": build, "port": str(port), "original": raw.name, "packed": packed.name,
              "packed_sha256": hashlib.sha256(new).hexdigest(), "original_sha256": hashlib.sha256(original).hexdigest(),
              "calibration_sha256": hashlib.sha256(calibration).hexdigest(), "status": "pending",
              "reason": "leftover-cleanup"}
    persist(journal, json.dumps(record, indent=2).encode())
    return journal


def clean(cable, port, *, key=None, apply=False, recover=None, log=print, backup_dir=BACKUP_DIR):
    """Report (and with apply=True, remove) leftover objects. Returns the removed IDs."""
    from k6_install import InstallError
    build = cable.capabilities().get("build_id")   # restore() re-checks it, authenticated if keyed
    if cable.info()["protocol"] < 5 or not build:
        raise InstallError("library cleanup needs packed-library firmware (cable protocol 5)")
    if recover is not None:
        new = load_recovery(recover, cable, build, port)
        restore(cable, bytes.fromhex(build), new, log, key=key)
        complete(recover)
        log(f"  recovered: published {recover}")
        return []
    original = cable.read(BASE, END - BASE)
    try:
        drop, new, before, after = plan(original)
    except ValueError as exc:
        raise InstallError(f"library cannot be cleaned: {exc}") from exc
    if not drop:
        log("No leftover pre-Flux data found; nothing to do.")
        return []
    log(f"Leftover pre-Flux data in slots {', '.join(map(str, drop))}: "
        f"{len(drop) * LEFTOVER_BYTES:,} bytes")
    log(f"  free space {before['free']:,} -> {after['free']:,} bytes "
        f"(largest free run {before['largest_free']:,} -> {after['largest_free']:,})")
    if not apply:
        log("  preview only; nothing was written")
        return drop
    journal = _save(backup_dir, build, port, original, new, cable.read(0xF000, 4096))
    log(f"  original library and recovery journal saved: {journal}")
    try:
        restore(cable, bytes.fromhex(build), new, log, key=key)
    except Exception:
        log(f"  cleanup did not finish. Leave the radio on and run: k6_install.py --port {port} "
            f"clean-library --recover {journal}")
        raise
    complete(journal)
    log(f"Removed leftover data from slots {', '.join(map(str, drop))}; all other objects kept unchanged.")
    return drop
