#!/usr/bin/env python3
"""Capture K6 emulator screenshots of each local Catalog module while it runs.

Each module gets its own fresh emulator (sim.k6ide.K6Workbench) and a
throwaway virtual SPI library holding only that module. The module is started
with the firmware's live-serial RUN request over the emulated programming
cable, exactly as the Catalog's Run button does on a real radio. LCD frames
are sampled while the firmware still reports the module as running; the last
such frame at or before --seconds is kept. A module that exits, faults or never
changes the standby screen gets no screenshot and is listed with the reason.

Simulator only: no physical radio, no RF. Images record real firmware pixels,
but nothing feeds the emulated receiver, so screens show idle/no-signal state.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

METHOD = "simulated_module_run"
RET_RE = re.compile(rb"K6 MOD ret=(-?\d+)")
LOADED_RE = re.compile(rb"K6 LIB run slot=\d+ r=(-?\d+)")


def blank_spi():
    from k6_user_store_migrate import BASE, END, compact
    spi = bytearray(b"\xff" * (2 * 1024 * 1024))
    spi[0xB000:0xB004] = b"AURA"  # first-boot settings marker for the emulator
    spi[BASE:END] = compact({})[0]
    return spi


def frame(workbench):
    with workbench.lock:
        return workbench.board.screen.ppm()


def save_png(raw: bytes, path: Path):
    import io
    from PIL import Image
    pixel = Image.open(io.BytesIO(raw))
    if pixel.size != (128, 64):
        raise ValueError(f"unexpected LCD geometry: {pixel.size}")
    pixel.resize((640, 320), Image.Resampling.NEAREST).save(path, optimize=True)


def capture_one(item, image: Path, temp: Path, seconds: float, key_file: Path | None,
                cable_only: bool, interval=0.4):
    """Run one module; return (raw_frame or None, info dict)."""
    from k6_catalog_sim_screenshots import write_bundle
    from k6_live import RUN, request_bytes
    from sim.k6emu.__main__ import overlay_module_bundle
    from sim.k6ide import K6Workbench
    import k6_install
    folder = temp / item["slug"]
    write_bundle([item], folder / "bundle")
    spi_file = folder / "spi.bin"
    spi_file.write_bytes(blank_spi())
    workbench = K6Workbench(image, spi_path=spi_file)
    info = {"seconds": seconds}
    try:
        key = None if cable_only else Path(k6_install.find_key(str(key_file) if key_file else None,
                                                                 create=False, log=lambda _: None))
        with workbench.lock:
            installed = overlay_module_bundle(workbench.board.flash_data, folder / "bundle", key, None)
            workbench.spi_data[:] = workbench.board.flash_data
            spi_file.write_bytes(workbench.spi_data)
            workbench._boot()  # the firmware scans the module table at startup
        if len(installed) != 1:
            raise RuntimeError(f"installed {len(installed)} modules")
        slot = installed[0][0]
        for _ in range(60):
            state = workbench.state()
            if state["error"]:
                raise RuntimeError(state["error"])
            if state["key_scans"] > 75:
                break
            time.sleep(.5)
        else:
            raise RuntimeError("firmware did not reach standby")
        time.sleep(1.0)
        standby = frame(workbench)
        with workbench.lock:
            start = len(workbench.board.uart_tx)
            begun = workbench.board.cycles
            # 0x100: allow a module built for a newer API level, as the Catalog does
            workbench.board.inject_uart_rx(request_bytes(RUN, 1, slot | 0x100))
        best, best_ms = None, 0.0
        deadline = time.time() + seconds + 30
        while time.time() < deadline:
            time.sleep(interval)
            with workbench.lock:
                log = bytes(workbench.board.uart_tx[start:])
                ms = (workbench.board.cycles - begun) / 96_000
                raw = workbench.board.screen.ppm()
            state = workbench.state()
            loaded = LOADED_RE.search(log)
            if loaded and int(loaded.group(1)) <= 0:
                info.update(outcome="load_failed", load_result=int(loaded.group(1)))
                return None, info
            ret = RET_RE.search(log)
            if ret:
                info.update(outcome="exited", ret=int(ret.group(1)), exit_ms=round(ms))
                break
            if state["error"] or not state["running"]:
                info.update(outcome="fault", error=state["error"] or "emulator stopped")
                break
            if loaded and raw != standby:
                best, best_ms = raw, ms
            if ms >= seconds * 1000:
                info.update(outcome="running")
                break
        else:
            info.update(outcome="timeout")
        if best is None:
            info.setdefault("outcome", "no_frame")
            info["reason"] = "no frame differing from standby while the module ran"
            return None, info
        if info["outcome"] != "running":
            # exited or faulted later: only keep frames from a module that was alive
            # for most of the window, otherwise it is likely an error screen
            if best_ms < seconds * 500:
                info["reason"] = f"module stopped after {round(best_ms)} ms"
                return None, info
        info["captured_ms"] = round(best_ms)
        info["uart"] = [line for line in log.decode("utf-8", "replace").splitlines()
                        if line.startswith("K6 MOD say ")][:6]
        return best, info
    finally:
        workbench.close()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--bundle-root", type=Path, default=ROOT)
    p.add_argument("--image", type=Path, required=True, help="built K6 firmware image")
    p.add_argument("--key-file", type=Path, default=None)
    p.add_argument("--cable-only", action="store_true",
                   help="firmware checks CRC tags (K6_CABLE_ONLY builds such as the 4-pack)")
    p.add_argument("--seconds", type=float, default=5.0, help="virtual run time before capture")
    p.add_argument("--out", type=Path, default=ROOT / "tools/k6_store_templates/static/module-shots")
    p.add_argument("--only", nargs="*", default=None, help="slugs to capture (default all)")
    args = p.parse_args()
    from k6_catalog_sim_screenshots import fixtures
    modules = fixtures(args.bundle_root.resolve())
    if args.only:
        modules = [m for m in modules if m["slug"] in set(args.only)]
    if not modules:
        p.error("no locally cached modules")
    args.out.mkdir(parents=True, exist_ok=True)
    manifest_path = args.out / "run-manifest.json"
    previous = {}
    if args.only and manifest_path.is_file():
        old = json.loads(manifest_path.read_text())
        if old.get("method") == METHOD and old.get("firmware_image_sha256") == hashlib.sha256(args.image.read_bytes()).hexdigest():
            previous = {r["slug"]: r for r in old.get("modules", []) + old.get("skipped", [])}
    records, skipped = {}, {}
    for slug, record in previous.items():
        (records if record.get("image") else skipped)[slug] = record
    with tempfile.TemporaryDirectory(prefix="k6-run-shots-") as folder:
        for item in modules:
            base = {k: item[k] for k in ("slug", "title", "status", "name", "id", "level", "source_sha")}
            records.pop(item["slug"], None); skipped.pop(item["slug"], None)
            try:
                raw, info = capture_one(item, args.image, Path(folder), args.seconds,
                                        args.key_file, args.cable_only)
            except Exception as exc:  # keep going; one bad module must not stop the run
                raw, info = None, {"outcome": "error", "reason": str(exc)}
            target = args.out / f"{item['slug']}-run.png"
            if raw is None:
                target.unlink(missing_ok=True)
                skipped[item["slug"]] = {**base, **info}
                print(f"SKIP {item['slug']}: {info.get('outcome')} {info.get('reason', info.get('ret', ''))}", flush=True)
                continue
            save_png(raw, target)
            records[item["slug"]] = {**base, **info, "kind": METHOD, "image": target.name,
                                     "pixel_sha": hashlib.sha256(raw).hexdigest()}
            print(f"SHOT {item['slug']} at {info['captured_ms']} ms ({info['outcome']})", flush=True)
    manifest_path.write_text(json.dumps(dict(
        method=METHOD,
        description="K6 firmware emulator LCD captured while the module was running (started by live RUN); "
                    "no radio signal is simulated, so receivers show idle screens",
        capture_source="sim.k6ide.K6Workbench / sim.k6emu",
        firmware_image_sha256=hashlib.sha256(args.image.read_bytes()).hexdigest(),
        seconds=args.seconds, count=len(records),
        modules=[records[k] for k in sorted(records)],
        skipped=[skipped[k] for k in sorted(skipped)]), indent=2) + "\n")
    print("DONE", len(records), "screenshots,", len(skipped), "skipped", flush=True)


if __name__ == "__main__":
    main()
