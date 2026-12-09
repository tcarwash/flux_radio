#!/usr/bin/env python3
"""Compile a single Flux RAM-module source for each compatible hardware ABI.

This prepares UNSIGNED, NON-INSTALLABLE PIC code and receipts. Installation
must separately sign for the chosen radio and verify its loader ABI, chip
identity, key, receiver capabilities, remaining RAM and selected serial.
The compiler backend is target-dependent; module *behavior* is not.
SPDX-License-Identifier: MIT
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
TARGETS = {
    "k6-fd6818b": ("k6", "K6M", "ARMv6-M", 1, 2),
    "k6-fd6818": ("k6", "K6M", "ARMv6-M", 1, 2),
    "uv21-v006": ("uv21", "U2M", "ARMv7E-M", 2, 1),
}
MODULES = {
    "rx_status": ROOT / "modules/portable/rx_status.c",
}
# Only a shared RX prefix is required by this module.
CAPS = ("say", "ticks", "fd_read", "fd_write", "delay_us", "tune", "rx_hz", "ms")


def compile_module(name: str, target: str, out_dir: Path, uv21_ref: str | None = None):
    if name not in MODULES or target not in TARGETS:
        raise ValueError(f"unsupported module or target: {name}/{target}")
    family, magic, arch, abi, level = TARGETS[target]
    src = MODULES[name]
    if family == "uv21":
        if not uv21_ref:
            raise ValueError("UV-21 requires --uv21-reference: pinned upstream sources")
        source = Path(uv21_ref).resolve()
        sys.path.insert(0, str(ROOT / "tools"))
        from flux_uv21_reference import validate_source
        validate_source(source)
    else:
        source = ROOT

    # Keep independently versioned modem packages in separate processes.
    # No radio ports, flash writers, signing keys or automatic installation.
    script = """
import pathlib,sys,json
if sys.argv[1]=='k6':
    from modem import k6mod as mod
else:
    from modem import uv21mod as mod
if sys.argv[1]=='k6':
    code,entry=mod.build(sys.argv[2], cflags=mod.CFLAGS+["-DFLUX_MODULE_TARGET_K6=1"])
else:
    code,entry=mod.build(sys.argv[2], defines=["FLUX_MODULE_TARGET_UV21=1"])
pathlib.Path(sys.argv[3]).write_bytes(code)
print(json.dumps({'entry':entry,'bytes':len(code),'sha256':__import__('hashlib').sha256(code).hexdigest()}))
"""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    # An unsigned code file is deliberately NOT a .k6m / .u2m installer.
    dest = out_dir / f"{name}.{target}.code.bin"
    done = subprocess.run([sys.executable, "-c", script, family, str(src), str(dest)],
                          cwd=source, text=True, capture_output=True, check=True)
    native = json.loads(done.stdout.strip())
    receipt = {
        "module": name, "target": target, "module_magic": magic,
        "loader_abi": abi, "minimum_api_level": level,
        "arch": arch, "source": str(src.relative_to(ROOT)),
        "source_sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
        "portable_services": list(CAPS),
        "signed": False, "installable": False,
        "compiler_result": native,
    }
    (out_dir / f"{name}.{target}.json").write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    return receipt


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("module", choices=sorted(MODULES))
    p.add_argument("--target", choices=[*TARGETS, "all"], required=True)
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--uv21-reference",
                   default=os.environ.get("FLUX_UV21_REFERENCE"))
    args = p.parse_args()
    for target in (TARGETS if args.target == "all" else [args.target]):
        print(json.dumps(compile_module(args.module, target, args.out_dir,
                                        args.uv21_reference), sort_keys=True))


if __name__ == "__main__":
    main()
