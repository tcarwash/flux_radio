#!/usr/bin/env python3
"""Target-scoped UV-21 U2M source catalog. Never touches a serial port."""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from flux_uv21_reference import REV, TARGET, PHYSICAL_TARGET, validate_source

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "radios/uv21-reference/catalog.json"
ID = re.compile(r"[a-z][a-z0-9_-]{0,31}\Z")


def manifest():
    data = json.loads(CATALOG.read_text())
    if (data["schema"], data["source_revision"], data["abi"], data["abi_version"], data["api_level"]) != (1, REV, "U2M", 2, 1):
        raise ValueError("unsupported UV-21 catalog metadata")
    if set(data["target_ids"]) != {TARGET, PHYSICAL_TARGET}:
        raise ValueError("UV-21 catalog target mismatch")
    found = set()
    for m in data["modules"]:
        name = m["id"]
        if not ID.fullmatch(name) or name in found or m["source"] != name + ".c":
            raise ValueError("invalid/duplicate UV-21 module identity")
        found.add(name)
        if any(not re.fullmatch(r"[A-Z][A-Z0-9_]*=[0-9]+", d) for d in m["defines"]):
            raise ValueError("unexpected module build define")
        if m["physical_tested"] is not False or m["rf_effect"] not in ("read-only", "receive-retune"):
            raise ValueError("catalog contains unreviewed hardware claim")
    return data


def entries(target=PHYSICAL_TARGET):
    data = manifest()
    if target not in data["target_ids"]:
        raise ValueError("this catalog is UV-21 U2M only; no K6 binaries")
    return data["modules"]


def compile_code(source, module):
    """Use the pinned upstream builder in a subprocess, never an imported K6 builder."""
    if isinstance(module, str):
        found = [m for m in entries() if m["id"] == module]
        if not found:
            raise ValueError("unknown UV-21 catalog module")
        module = found[0]
    elif module not in entries():
        raise ValueError("module is not from the pinned catalog")
    source = validate_source(source, require_sotto=False)
    src = source / "radios/uv21/mod" / module["source"]
    if not src.is_file():
        raise ValueError("pinned source file missing")
    script = """
import sys,struct
from modem import uv21mod
code,entry=uv21mod.build(sys.argv[1],sys.argv[2:])
sys.stdout.buffer.write(struct.pack('<II',len(code),entry)+code)
"""
    blob = subprocess.check_output([sys.executable, "-c", script, str(src),
                                    *module["defines"]], cwd=source)
    if len(blob) < 9:
        raise ValueError("missing module compilation output")
    import struct
    n, entry = struct.unpack_from("<II", blob)
    if n != len(blob) - 8 or not n or n + 16 + 8 > 12288 - 256 or entry >= n or entry & 1:
        raise ValueError("module exceeds U2M runtime arena or has invalid entry")
    return blob[8:], entry


def stage(source, output, target=PHYSICAL_TARGET, ids=()):
    """Compile raw position-independent code and produce a reproducible manifest.

    This deliberately does NOT sign or install modules. Emulator signatures use
    a different public test key; physical signing requires a separate explicit
    process and the radio's real key.
    """
    modules = entries(target)
    selected = [m for m in modules if not ids or m["id"] in ids]
    if ids and set(ids) != {m["id"] for m in selected}:
        raise ValueError("unknown/duplicate catalog module id")
    validate_source(source, require_sotto=False)
    output = Path(output).expanduser().resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError("output catalog directory must be empty")
    # Build in memory first, avoiding partially staged files on compile failure.
    products = []
    for m in selected:
        code,entry = compile_code(source,m)
        products.append((m,code,entry))
    output.mkdir(parents=True, exist_ok=True)
    staged = []
    for m,code,entry in products:
        (output / (m["id"] + ".code.bin")).write_bytes(code)
        staged.append({**m, "code_bytes": len(code), "entry_offset": entry,
                       "sha256": hashlib.sha256(code).hexdigest(),
                       "code_file": m["id"] + ".code.bin"})
    receipt = {"schema": 1, "target": target, "abi": "U2M",
               "abi_version": 2, "api_level": 1, "source_revision": REV,
               "signed": False, "ready_for_radio": False,
               "note": "Unsigned raw code, NOT a radio-installable U2M image.",
               "modules": staged}
    (output / "catalog.json").write_text(json.dumps(receipt,indent=2) + "\n")
    return receipt
