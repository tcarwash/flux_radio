#!/usr/bin/env python3
"""Build complete Flux host using original FD6818 with bounded Flux library.

This is the same shared Flux patch pipeline as FD6818B, not a new firmware.
No USB connection or flashing is performed. TX and factory/calibration NOR
writes stay disabled; only the opted-in KUL2 allocation is writable.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import tempfile
import struct
import subprocess
import shutil

from k6_flash_policy import flash_bytes
from k6_target_packs import describe
from k6_build_lock import exclusive_build

ROOT = Path(__file__).resolve().parents[1]
AURA_SOURCE = Path("/storage5/dev/aura-k6-fd6818-reference-20261208")
AURA_PIN = "c3aeb17aec0fd09dccf931b52f6c7d5dbf72e7ac"
BUILD = ROOT / "firmware/k6-aura/build-fd6818.sh"
# The build generator still writes to a historically shared Aura worktree.
# NEVER use it as persistent FD6818 evidence: the next B-chip build
# resets its generated pager/ABI source. Keep a verified image-bound
# copy of the original-chip source, and serialize against B builds.
BUILD_STAGE = ROOT / "firmware/k6-aura/build/aura-fd6818b-port"
OUT = ROOT / "firmware/k6-aura/out-fd6818"
STAGE = OUT / "source-evidence"
IMAGE = OUT / "flux-fd6818.bin"
LIMIT = 122880
EVIDENCE_FILES = (
    "build.rs", "src/main.rs", "src/drivers/norflash.rs",
    "src/drivers/mod.rs", "src/device/radio.rs",
    "src/app/pager.rs", "src/app/launcher.rs", "src/app/keyfn.rs",
)

def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def save_source_evidence() -> None:
    """Snapshot the ACTUAL original-chip compiled source under build lock.

    Other K6 builds may later reuse BUILD_STAGE, but cannot change this
    image-bound receipt. Never copy source from B-chip output as proof.
    """
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".original-source-", dir=OUT) as tmp:
        temp = Path(tmp) / "source-evidence"
        hashes = {}
        for rel in EVIDENCE_FILES:
            src = BUILD_STAGE / rel
            if not src.is_file():
                raise ValueError(f"original-chip build source missing: {rel}")
            dest = temp / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
            hashes[rel] = _digest(dest)
        (temp / "evidence.json").write_text(json.dumps({
            "schema": 1, "target": "k6-fd6818",
            "image_sha256": _digest(IMAGE),
            "source_pin": AURA_PIN,
            "files": hashes,
        }, sort_keys=True, indent=2) + "\n")
        if STAGE.exists():
            shutil.rmtree(STAGE)
        temp.rename(STAGE)

def verify_source_evidence() -> None:
    manifest = json.loads((STAGE / "evidence.json").read_text())
    if (manifest.get("schema") != 1 or
        manifest.get("target") != "k6-fd6818" or
        manifest.get("source_pin") != AURA_PIN or
        manifest.get("image_sha256") != _digest(IMAGE) or
        set(manifest.get("files", {})) != set(EVIDENCE_FILES)):
        raise ValueError("original FD6818 source evidence does not match this image")
    for rel in EVIDENCE_FILES:
        source = STAGE / rel
        if not source.is_file() or _digest(source) != manifest["files"][rel]:
            raise ValueError(f"original FD6818 source evidence changed: {rel}")

def preflight():
    if not BUILD.exists() or not AURA_SOURCE.is_dir():
        raise ValueError("missing original-FD6818 full host sources")
    if subprocess.check_output(
        ["git", "-C", str(AURA_SOURCE), "cat-file", "-t", AURA_PIN], text=True
    ).strip() != "commit":
        raise ValueError("pinned Aura source revision unavailable")
    if not (ROOT / "c/fixed/fx.h").is_file():
        raise ValueError("sotto submodule is uninitialized; build cannot proceed")
    return True

def inspect(*, plan=None):
    data=IMAGE.read_bytes()
    used=flash_bytes((OUT / "size.txt").read_text())
    if used != len(data) or not 1 <= used <= LIMIT:
        raise ValueError(f"FD6818 linked image flash mismatch/limit: {used}, {len(data)}")
    verify_source_evidence()
    sp, pc=struct.unpack_from("<II",data)
    if not (0x20001028 <= sp <= 0x20006000 and pc & 1
            and 0x08002000 <= (pc & ~1) < 0x08002000 + len(data)):
        raise ValueError("invalid K6 application vectors")
    guard=STAGE / "src/drivers/norflash.rs"
    main=STAGE / "src/main.rs"
    radio=STAGE / "src/device/radio.rs"
    api=STAGE / "src/app/pager.rs"
    if any(not p.exists() or 'k6_fd6818_stock_preserve' not in p.read_text()
           for p in (guard,main,radio,api)):
        raise ValueError("FD6818 factory-preservation, ABI or TX guards absent")
    launcher=(STAGE / "src/app/launcher.rs").read_text()
    if not all(
        marker in launcher for marker in (
            '#[cfg(not(k6_no_native_fm))]',
            'LauncherEntry::FmRadio',
            'LauncherEntry::Blowfang',
        )
    ):
        raise ValueError("original-chip broadcast FM menu gate missing")
    if 'pub mod fd6818;' not in (STAGE / "src/drivers/mod.rs").read_text():
        raise ValueError("original FD6818 driver not present")
    return {
        "target": "k6-fd6818",
        "profile": "-".join(plan["packs"]) if plan else "base",
        "kind": "full Flux host, original FD6818 driver, bounded Flux KUL2 store",
        "source_pin": AURA_PIN,
        "image_bytes": len(data),
        "flash_remaining_bytes": LIMIT - used,
        "static_ram_bytes": sum(
            int(f[1]) for line in (OUT / "size.txt").read_text().splitlines()
            if (f := line.split()) and f[0] in (".data",".bss",".uninit",".ram0")
        ),
        "image_sha256": hashlib.sha256(data).hexdigest(),
        "app_origin": "0x08002000",
        "module_api_level": 23,
        "packs": list(plan["packs"]) if plan else ["base"],
        "capabilities": list(plan["capabilities"]) if plan else ["module-loader"],
        "modules_pending_install": list(plan["modules_pending_install"]) if plan else [],
        "modules_installed": [],
        "module_install_allowed": bool(plan and plan["module_install_allowed"]),
        "broadcast_fm_menu_enabled": False,
        "normal_vhf_uhf_fm_enabled": True,
        "rx_only_data_enabled": bool(plan and 'data' in plan['packs']),
        "fsk_rx_implementation": "fd6818-0x4819-fixed-16-byte-rx" if plan and 'data' in plan['packs'] else "disabled",
        "fsk_tx_allowed": False,
        "tx_allowed": False,
        "external_nor_writes_allowed": True,
        "external_nor_write_range": ["0x110000", "0x190000"],
        "calibration_writes_allowed": False,
        "stock_formatting_allowed": False,
        "hardware_flash_allowed": False,
    }

def build(packs=("base",), theme="flux", tx_profile="ce"):
    preflight()
    plan=describe("k6-fd6818",packs,theme=theme,tx_profile=tx_profile,enforce=True)
    env=os.environ.copy()
    env.update({
        "AURA_REPO": str(AURA_SOURCE),
        "K6_AURA_FEATURES": ",".join(plan["cargo_features"]),
        "K6_THEME": plan["theme"],
        "K6_TX_PROFILE": plan["tx_profile"],
        "K6_MODULE_REMOVE": "1",
    })
    env.update(plan["build_environment"])
    # The wrapper independently vets firmware feature flags, stock-flash
    # protection and all memory/OTA/FSK/voice gates.
    with exclusive_build():  # same lock used by FD6818B pack compiler
        subprocess.run(["sh",str(BUILD)],cwd=ROOT,env=env,check=True)
        save_source_evidence()
        receipt=inspect(plan=plan)
        (OUT / "full-build-receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
        # Snapshot this profile's safety evidence in the same folder as
        # its firmware image; future B-chip builds cannot silently alter it.
        label="-".join(plan["packs"])
        folder=OUT / "profiles" / label
        folder.mkdir(parents=True,exist_ok=True)
        for name in ("flux-fd6818.bin","size.txt","full-build-receipt.json"):
            shutil.copyfile(OUT / name, folder / name)
        profile_stage=folder/"source-evidence"
        if profile_stage.exists():
            shutil.rmtree(profile_stage)
        shutil.copytree(STAGE, profile_stage)
        receipt["profile_directory"]=str(folder)
    return receipt

if __name__ == "__main__":
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("packs",nargs="*",default=["base"])
    args=p.parse_args()
    print(json.dumps(build(args.packs),indent=2))
