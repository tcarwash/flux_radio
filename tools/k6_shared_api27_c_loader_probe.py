#!/usr/bin/env python3
"""Rebuild ONLY the simulated K6 API27 C loader in a copied Aura archive.

Experimental firmware generated copies can link Rust API27 while retaining a
C loader compiled with a lower KM_LEVEL. The linked ELF symbol budget cannot
catch that mismatch. For offline emulator qualification only, compile the
loader at exact API27, cable-only CRC32 verification, and KUL2 ownership.

This never edits source/canonical generated trees, uses no private keys, and
does not install or flash anything. The caller must separately rebuild Aura
and execute a level-27 module to verify C/Rust integration.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
NAMES = ("k6_mod.o", "k6_lib.o")
FLAGS = (
    "--target=thumbv6m-none-eabi", "-mcpu=cortex-m0", "-mthumb",
    "-mfloat-abi=soft", "-Oz", "-std=c99", "-ffreestanding",
    "-fno-builtin", "-ffunction-sections", "-fdata-sections",
    "-Wall", "-Wno-unused-function", "-Wno-unused-variable",
    "-DK6_MODE_REGISTRY=1", "-DK6_PACKET_MAILBOX=1",
    "-DKM_CABLE_ONLY=1", "-DK6_SHARED_CRC32=1",
)


def preflight(work: Path) -> tuple[Path, Path]:
    work = work.resolve()
    if not work.name.startswith("aura-shared-stack-api27-copy-"):
        raise ValueError("use a separate aura-shared-stack-api27-copy-* tree")
    pager, main = work/"src/app/pager.rs", work/"src/main.rs"
    archive = work/"lib/libsotto_k6.a"
    if not archive.is_file() or not pager.is_file() or not main.is_file():
        raise ValueError("missing generated copy sources or archived C library")
    if '#[link_name = "K6_SHARED_RESIDENT"]' not in pager.read_text():
        raise ValueError("copy lacks opt-in Rust API27 C owner")
    if "k6_shared_probe_init" not in main.read_text():
        raise ValueError("copy lacks resident initializer")
    if not (ROOT/"c/k6/k6_mod.c").is_file():
        raise ValueError("missing module C source")
    members = subprocess.check_output(["llvm-ar", "t", str(archive)],
                                      text=True).splitlines()
    for name in NAMES:
        if members.count(name) != 1:
            raise ValueError(f"expected one {name} in archive")
    return work, archive


def apply(work: Path) -> Path:
    work, archive = preflight(work)
    with tempfile.TemporaryDirectory(prefix=".api27-c-loader-", dir=work/"lib") as td:
        temp = Path(td)
        objects = []
        for source, extra in (("k6_mod", ()), ("k6_lib", ("-DKM_USER_STORE=1",))):
            obj = temp/(source+".o")
            subprocess.run(["clang", *FLAGS, *extra, "-I"+str(ROOT/"c"),
                            "-c", str(ROOT/"c/k6"/(source+".c")),
                            "-o", str(obj)], check=True)
            objects.append(obj)
        new_archive = temp/"libsotto_k6.a"
        shutil.copy2(archive, new_archive)
        subprocess.run(["llvm-ar", "r", str(new_archive),
                        *(str(obj) for obj in objects)], check=True)
        subprocess.run(["llvm-ar", "s", str(new_archive)], check=True)
        os.replace(new_archive, archive)
    return archive


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("copy", type=Path)
    p.add_argument("--sim-only", action="store_true", required=True,
                   help="acknowledge CRC-only simulation; not a keyed production build")
    args = p.parse_args()
    print("Offline API27 C loader copied archive:", apply(args.copy))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
