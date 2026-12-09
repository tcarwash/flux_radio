#!/usr/bin/env python3
"""Build complete Flux host using original FD6818, preserving all factory NOR.

This is the same shared Flux patch pipeline as FD6818B, not a new firmware.
No USB connection or flashing is performed. TX and all NOR writes are
hard-disabled until the storage migration and board behavior are validated.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess

from k6_flash_policy import flash_bytes

ROOT = Path(__file__).resolve().parents[1]
AURA_SOURCE = Path("/storage5/dev/aura-k6-fd6818-reference-20261208")
AURA_PIN = "c3aeb17aec0fd09dccf931b52f6c7d5dbf72e7ac"
BUILD = ROOT / "firmware/k6-aura/build-fd6818.sh"
STAGE = ROOT / "firmware/k6-aura/build/aura-fd6818b-port"
OUT = ROOT / "firmware/k6-aura/out-fd6818"
IMAGE = OUT / "flux-fd6818.bin"
LIMIT = 122880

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

def inspect():
    data=IMAGE.read_bytes()
    used=flash_bytes((OUT / "size.txt").read_text())
    if used != len(data) or not 1 <= used <= LIMIT:
        raise ValueError(f"FD6818 linked image flash mismatch/limit: {used}, {len(data)}")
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
        "profile": "base",
        "kind": "full Flux host, original FD6818 driver, stock-preserving",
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
        "broadcast_fm_menu_enabled": False,
        "normal_vhf_uhf_fm_enabled": True,
        "tx_allowed": False,
        "external_nor_writes_allowed": False,
        "stock_formatting_allowed": False,
        "hardware_flash_allowed": False,
    }

def build():
    preflight()
    env=os.environ.copy()
    env.update({
        "AURA_REPO": str(AURA_SOURCE),
        "K6_AURA_FEATURES": "blowfang-host,lean,spilib,txdog-quiet",
        "K6_FD6818_STOCK_PRESERVE": "1",
        "K6_SOTTO_SERVICE": "0",
        "K6_OTA_SERVICE": "0",
        "K6_FSK_RX_SERVICE": "0",
        "K6_NATIVE_FM": "0",
        "K6_MODULE_REMOVE": "1",
        "K6_MOD_KEY_FILE": "",
    })
    # The wrapper refuses conflicting flags; any nonzero exit aborts.
    subprocess.run(["sh",str(BUILD)],cwd=ROOT,env=env,check=True)
    receipt=inspect()
    (OUT / "full-build-receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
    return receipt

if __name__ == "__main__":
    print(json.dumps(build(),indent=2))
