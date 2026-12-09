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
import re
import subprocess
import sys
import tempfile
import shutil

ROOT = Path(__file__).resolve().parents[1]
TARGETS = {
    "k6-fd6818b": ("k6", "K6M", "ARMv6-M", 1, 2),
    "k6-fd6818": ("k6", "K6M", "ARMv6-M", 1, 2),
    "uv21-v006": ("uv21", "U2M", "ARMv7E-M", 2, 1),
}
# These are actual standalone module arenas, not total MCU SRAM. Code size
# and a conservative execution/scratch reserve are both admission gates.
ARENA = {"k6": 11776, "uv21": 12288}
HEADER_AND_TAG = 24
CAPS = ("say", "ticks", "fd_read", "fd_write", "delay_us", "tune", "rx_hz", "ms")
# Semantic services are provided by a target backend, never by an
# application's direct RF register code. Physical radio capability is a
# second, independent admission check against its target manifest.
HAL_CAPS = frozenset(("device-id", "signal-estimate-dbm", "noise-diagnostic",
                      "status-diagnostic", "receiver-wide", "safe-tune",
                      "wait-us"))
# Timed inputs are distinct from speaker monitor and ordinary RSSI. The
# contracts support future AF/IF/IQ providers, but no currently attached
# UV-21 U2M host implements any sample input.
TIMED_CAPS = frozenset(("tone-gate-poll", "af-pcm-s16", "if-onebit", "iq-s16"))
CATALOG_PATH = ROOT / "modules/portable/catalog.json"
TARGETS_PATH = ROOT / "radios/profiles/targets.json"


def catalog(path=CATALOG_PATH):
    data = json.loads(Path(path).read_text())
    if data.get("schema") != 1 or not isinstance(data.get("modules"), list):
        raise ValueError("unknown portable module catalog schema")
    found = {}
    for item in data["modules"]:
        name = item.get("id", "")
        if (not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", name)
                or name in found or item.get("source") != name + ".c"):
            raise ValueError("invalid or duplicate portable module id/source")
        if (item.get("tx_required") is not False
                or item.get("physical_tested") is not False
                or not isinstance(item.get("max_code_bytes"), int)
                or not 0 < item["max_code_bytes"] <= 8192
                or not isinstance(item.get("min_arena_spare_bytes"), int)
                or not 1024 <= item["min_arena_spare_bytes"] <= 4096):
            raise ValueError("portable catalog requires bounded RX-only modules")
        if (not set(item.get("required_api", [])) <= set(CAPS)
                or not set(item.get("required_rx_services", []))
                    <= {"tune", "rssi-estimate", "relative-bandwidth"}
                or not set(item.get("allowed_targets", [])) <= set(TARGETS)
                or not item.get("allowed_targets")
                or not item.get("required_hal_services")
                or not set(item["required_hal_services"]) <= HAL_CAPS
                or len(item["required_hal_services"]) != len(set(item["required_hal_services"]))
                or not set(item.get("required_timed_rx_services", [])) <= TIMED_CAPS
                or len(item.get("required_timed_rx_services", [])) !=
                   len(set(item.get("required_timed_rx_services", [])))):
            raise ValueError("unsupported portable module capability/target")
        found[name] = item
    return found


CATALOG = catalog()
MODULES = {name: ROOT / "modules/portable" / spec["source"]
           for name, spec in CATALOG.items()}

# A lightweight fail-closed boundary on source-portable applications.
# Not a full C parser or a security sandbox. In particular, an included
# common helper must also be reviewed; the current portable RX kernels
# have native tests asserting they accept only an opaque semantic HAL.
DIRECT_HARDWARE = (
    (re.compile(r"->\s*(?:fd_read|fd_write|tune|tx_on|tx_off|tx_pa)\s*\("),
     "raw RF operation"),
    (re.compile(r"\b(?:KM_RSSI_DBM|REG_[0-9A-F]+|GPIO[A-Z]|DMA[0-9]+)\b"),
     "chip or board register macro"),
    (re.compile(r"\b0x(?:400|480)[0-9a-fA-F]{5}\b"),
     "direct MMIO address"),
    (re.compile(r"#[ \t]*include[ \t]*[\"<][^\"\n>]*(?:k6_mod\.h|uv21_mod\.h|"
                r"bk4829\.h|flux_k6_rx_backend\.h|flux_uv21_rx_backend\.h|"
                r"bk48xx_rx_backend\.h)[\">]"),
     "target-only header"),
)


def validate_portable_source(source: Path) -> None:
    body = source.read_text()
    for pattern, message in DIRECT_HARDWARE:
        if pattern.search(body):
            raise ValueError(f"portable source crosses hardware boundary ({message}): {source.name}")


def admission(name: str, target: str):
    if name not in CATALOG or target not in TARGETS:
        raise ValueError(f"unsupported module or target: {name}/{target}")
    spec = CATALOG[name]
    if target not in spec["allowed_targets"]:
        raise ValueError(f"{name} does not support target {target}")
    registry = json.loads(TARGETS_PATH.read_text())
    if registry.get("schema") != 1:
        raise ValueError("hardware target registry schema changed")
    found = [t for t in registry["targets"] if t["id"] == (
        "uv21" if target == "uv21-v006" else target)]
    if len(found) != 1:
        raise ValueError(f"no unique hardware target identity for {target}")
    hardware = found[0]
    family, magic, arch, abi, level = TARGETS[target]
    # Do not accept a target registry edit that silently redirects our
    # tested compiler/loader combination to a different CPU or module ABI.
    if (hardware["cpu"] != ("cortex-m0" if family == "k6" else "cortex-m4")
        or (family == "k6" and not hardware["module_abi"].startswith("k6-v1"))
        or (family == "uv21" and "U2M" not in hardware["module_abi"])):
        raise ValueError("target CPU or module ABI does not match compiler")
    missing = sorted(set(spec["required_rx_services"]) -
                     set(hardware.get("rx_services", [])))
    if missing:
        raise ValueError(f"{name} not admitted on {target}: missing {missing}")
    missing_hal = sorted(set(spec["required_hal_services"]) -
                         set(hardware.get("rx_hal_services", [])))
    if missing_hal:
        raise ValueError(f"{name} not admitted on {target}: missing HAL {missing_hal}")
    required_timed = set(spec.get("required_timed_rx_services", []))
    actual_timed = set(hardware.get("timed_rx_services", []))
    if not actual_timed <= TIMED_CAPS:
        raise ValueError("unknown timed receive service in target registry")
    missing_timed = sorted(required_timed - actual_timed)
    if missing_timed:
        raise ValueError(f"{name} not admitted on {target}: missing timed RX {missing_timed}")
    if not MODULES[name].is_file():
        raise ValueError("portable source missing")
    validate_portable_source(MODULES[name])
    return {
        "module": name, "target": target, "module_magic": magic,
        "loader_abi": abi, "minimum_api_level": level,
        "arch": arch, "target_status": hardware["status"],
        "required_api": list(spec["required_api"]),
        "required_rx_services": list(spec["required_rx_services"]),
        "required_hal_services": list(spec["required_hal_services"]),
        "required_timed_rx_services": list(spec.get("required_timed_rx_services", [])),
        "available_timed_rx_services": list(hardware.get("timed_rx_services", [])),
        "timed_rx_evidence": hardware.get("timed_rx_evidence", "not validated"),
        "hal_boundary_checked": True,
        # Optional host UI is not a hard dependency. A U2M level-1 radio
        # still runs the same module with serial-only reporting, but the
        # build receipt makes the emulator-tested UI2 capability visible.
        "optional_host_services": list(hardware.get("module_optional_services", [])),
        "host_api_level_observed": hardware.get("module_host_api_level"),
        "host_api_validation": hardware.get("module_host_validation", "not separately qualified"),
        "module_arena_bytes": ARENA[family],
        "max_code_bytes": spec["max_code_bytes"],
        "min_arena_spare_bytes": spec["min_arena_spare_bytes"],
        "physical_tested": False,
        "signed": False, "installable": False
    }


def compile_module(name: str, target: str, out_dir: Path, uv21_ref: str | None = None):
    accepted = admission(name, target)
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
    spare = ARENA[family] - HEADER_AND_TAG - native["bytes"]
    if (native["entry"] < 0 or native["entry"] >= native["bytes"]
            or native["entry"] & 1
            or native["bytes"] > accepted["max_code_bytes"]
            or spare < accepted["min_arena_spare_bytes"]):
        dest.unlink(missing_ok=True)
        raise ValueError(f"{name}/{target}: native module exceeds arena or budget")
    receipt = {
        **accepted,
        "source": str(src.relative_to(ROOT)),
        "source_sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
        "portable_services": list(CAPS),
        "arena_spare_bytes": spare,
        "compiler_result": native,
    }
    (out_dir / f"{name}.{target}.json").write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    return receipt


def stage(names, target: str, output, uv21_ref=None):
    """Atomically stage unsigned code and catalog receipts for one native ABI.

    Nothing is signed or loadable on a physical device. A rejected or
    failed compile leaves the destination unchanged, including if another
    module fails after the first has compiled.
    """
    names = list(names)
    if not names or len(names) != len(set(names)):
        raise ValueError("select at least one distinct module")
    # Admission has no build-side effects; fail before creating a directory.
    for name in names:
        admission(name, target)
    output = Path(output).expanduser().resolve()
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError("portable stage output directory must be empty")
    output.parent.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix=".flux-unsigned-", dir=output.parent))
    try:
        products = [compile_module(name,target,scratch,uv21_ref)
                    for name in names]
        manifest = {
            "schema": 1, "kind": "flux-portable-source-catalog",
            "target": target, "signed": False,
            "installable": False, "ready_for_radio": False,
            "modules": products
        }
        (scratch / "catalog.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        if output.exists():
            output.rmdir()  # proved empty above; never overwrite artifacts
        scratch.replace(output)
        return manifest
    finally:
        if scratch.exists():
            shutil.rmtree(scratch)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("module", nargs="?", choices=sorted(MODULES))
    p.add_argument("--target", choices=[*TARGETS, "all"], default="all")
    p.add_argument("--out-dir", type=Path)
    p.add_argument("--list", action="store_true", help="show shared module catalog")
    p.add_argument("--plan", action="store_true", help="check capabilities without compiling")
    p.add_argument("--uv21-reference",
                   default=os.environ.get("FLUX_UV21_REFERENCE"))
    args = p.parse_args()
    if args.list:
        if args.module or args.out_dir or args.plan:
            p.error("--list accepts no module, --out-dir or --plan")
        print(json.dumps({"schema": 1, "modules": CATALOG}, sort_keys=True, indent=2))
        return
    if not args.module:
        p.error("a module id is required")
    if not args.plan and not args.out_dir:
        p.error("--out-dir is required for native compilation")
    for target in (TARGETS if args.target == "all" else [args.target]):
        result = (admission(args.module, target) if args.plan else
                  compile_module(args.module, target, args.out_dir,
                                 args.uv21_reference))
        print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
