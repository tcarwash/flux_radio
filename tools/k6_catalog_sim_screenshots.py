#!/usr/bin/env python3
"""Capture genuine K6 emulator Catalog selections for installed module binaries.

This renders real firmware LCD pixels via sim.k6ide, not a synthetic text mock.
It does not run the selected module or claim an on-module UI screenshot.
Requires a local built K6 image, current local module bundle directory, and
its matching module signing key. All SPI activity is virtual; never touches RF.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from sim.k6ide import K6Workbench
from k6_user_store_migrate import BASE, END, compact
from k6_install import AUTO_SLOTS
from modem import k6mod


def fixtures(root: Path):
    from k6_store import ModuleStore
    import k6_store
    k6_store.ROOT = root
    repo = ModuleStore(config=root / "config" / "flux-catalog-screenshot-empty.json", cache=root / ".sim-screenshot-cache")
    result = []
    for entry in repo.catalog():
        source = Path(entry["path"])
        if source.parent.resolve() != (root / "local-modules").resolve():
            continue
        bundle = source / "manifest.json"
        try:
            manifest = json.loads(bundle.read_text())
            modules = [m for m in manifest["library"] if m.get("kind") == "module"]
            if len(modules) != 1 or not source.name.replace("-", "").replace("_", "").isalnum():
                continue
            mod = modules[0]
            data = (source / mod["file"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != manifest["sha256"][mod["file"]]:
                raise ValueError("module bundle hash mismatch")
            if len(data) + 48 > 16384:
                raise ValueError("module exceeds slot")
            result.append(dict(slug=source.name, title=entry["title"], status=entry["status"],
                               name=mod["name"], id=mod["id"], level=mod["level"],
                               data=data, source_sha=hashlib.sha256(data).hexdigest()))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"SKIP {source.name}: {exc}", flush=True)
    return result


def write_bundle(selected, path: Path):
    path.mkdir(parents=True)
    manifest = {"format": 1, "build_id": "0000000000000000", "library": [], "sha256": {}}
    for i, item in enumerate(selected):
        name = f"{i:02d}.bin"
        (path / name).write_bytes(item["data"])
        manifest["library"].append(dict(id=item["id"], kind="module", name=item["name"],
                                        level=item["level"], file=name))
        manifest["sha256"][name] = item["source_sha"]
    (path / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


def press(workbench: K6Workbench, key: str, down_seconds=0.42, up_seconds=0.38):
    workbench.press(key, True)
    time.sleep(down_seconds)
    workbench.press(key, False)
    time.sleep(up_seconds)
    state = workbench.state()
    if state["error"] or not state["running"]:
        raise RuntimeError(f"emulator stopped after {key}: {state['error']}")


def snapshot(workbench, output: Path):
    from PIL import Image
    with workbench.lock:
        raw = workbench.board.screen.ppm()
    pixel = Image.open(io.BytesIO(raw))
    if pixel.size != (128, 64):
        raise ValueError(f"unexpected LCD geometry: {pixel.size}")
    pixel.resize((640, 320), Image.Resampling.NEAREST).save(output, optimize=True)
    return hashlib.sha256(raw).hexdigest()


def capture_batch(items, image: Path, key_file: Path | None, destination: Path, temp: Path, batch: int):
    bundle = temp / f"bundle-{batch}"
    write_bundle(items, bundle)
    spi = bytearray(b"\xff" * (2 * 1024 * 1024))
    spi[0xB000:0xB004] = b"AURA"  # first-boot settings marker for the emulator
    spi[BASE:END] = compact({})[0]
    spi_file = temp / f"spi-{batch}.bin"
    spi_file.write_bytes(spi)
    workbench = K6Workbench(image, spi_path=spi_file)
    try:
        installed = workbench.load(bundle, key_file, None)
        if len(installed) != len(items):
            raise RuntimeError(f"installed only {len(installed)} / {len(items)}")
        print("BATCH", batch, "installed", [(a,b) for a,b,_ in installed],flush=True)
        for _ in range(30):
            state = workbench.state()
            if state["key_scans"] > 75:
                break
            if state["error"]:
                raise RuntimeError(state["error"])
            time.sleep(.6)
        else:
            raise RuntimeError("K6 did not finish initializing its menu")
        for key in ("MENU", "DOWN", "DOWN", "MENU"):
            press(workbench, key)
        state = workbench.state()
        for attempt in range(3):
            # Menu entry is asynchronous; an extra MENU after it starts would
            # *run* AURA RADIO. Wait for enumeration before considering retries.
            time.sleep(2.5)
            state = workbench.state()
            if f"K6 MENU open modules={len(items)}" in state["uart"]:
                break
            if attempt < 2:
                press(workbench, "MENU", down_seconds=.48, up_seconds=.8)
        else:
            snapshot(workbench, destination / f"_debug-menu-{batch}.png")
            raise RuntimeError(f"K6 Catalog did not open (scans {state['key_scans']}, ms {state['virtual_ms']}): {state['uart'][-300:]!r}")
        if 'K6 MENU run row=' in state['uart'].split(f'K6 MENU open modules={len(items)}')[-1]:
            raise RuntimeError('selection menu exited before captures')
        previous = snapshot(workbench, temp / f"catalog-{batch}.png")
        records = []
        for index, item in enumerate(items):
            press(workbench, "DOWN")
            target = destination / f"{item['slug']}-sim.png"
            sha = snapshot(workbench, target)
            if sha == previous:
                # A slow frame can be pending even after the key edge. Do not
                # inject a second Down: that could skip an unseen row.
                for _ in range(5):
                    time.sleep(.45)
                    sha = snapshot(workbench, target)
                    if sha != previous:
                        break
                else:
                    raise RuntimeError(f"unchanged LCD after selecting {item['slug']}")
            previous = sha
            record = {k:item[k] for k in ('slug','title','status','name','id','level','source_sha')}
            record.update(kind="simulated_catalog_selection", image=target.name,
                          pixel_sha=sha, index_in_batch=index+1, batch=batch)
            records.append(record)
            print(f"SHOT {batch} {index+1}/{len(items)} {item['slug']} {sha[:10]}",flush=True)
        return records
    finally:
        workbench.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle-root', type=Path, required=True)
    p.add_argument('--image', type=Path, required=True)
    p.add_argument('--key-file', type=Path, default=None)
    p.add_argument('--out', type=Path, default=ROOT/'tools/k6_store_templates/static/module-shots')
    p.add_argument('--batch-size', type=int, default=18)
    args = p.parse_args()
    if not 1 <= args.batch_size <= min(22, len(AUTO_SLOTS)):
        p.error('choose batch size 1..22')
    all_modules = fixtures(args.bundle_root.resolve())
    if not all_modules:
        p.error('no locally cached modules')
    args.out.mkdir(parents=True, exist_ok=True)
    # No module-specific code is executed, only the firmware's own Catalog UI.
    with tempfile.TemporaryDirectory(prefix="k6-catalog-sim-") as folder:
        temp = Path(folder)
        all_records=[]
        for start in range(0,len(all_modules),args.batch_size):
            items=all_modules[start:start+args.batch_size]
            all_records.extend(capture_batch(items,args.image,args.key_file,args.out,temp,start//args.batch_size+1))
    (args.out/'manifest.json').write_text(json.dumps(dict(method='simulated_catalog_selection',
        description='K6 firmware emulator LCD captured with selected module in on-radio Catalog; not a module execution screenshot',
        capture_source='sim.k6ide.K6Workbench / sim.k6emu.SC5260',
        input_note='Simulator-only, from a temporary virtual KUL2 library with exactly the listed module binaries; no radio access or module execution.',
        firmware_image_sha256=hashlib.sha256(args.image.read_bytes()).hexdigest(),
        count=len(all_records),modules=all_records),indent=2)+'\n')
    print('DONE',len(all_records),'screenshots',flush=True)

if __name__ == '__main__':main()
