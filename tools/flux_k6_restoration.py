#!/usr/bin/env python3
"""Read-only K6 restoration checkpoint; never contacts or changes a radio.

Validates the complete B-chip four-pack, locally staged module catalog,
and the separately guarded original FD6818 firmware. Source readiness
does not imply K6 physical restoration or permission to start the UV-21
port. The latter needs an independently recorded physical acceptance.
"""
from __future__ import annotations
import argparse
import ast
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "config/flux-k6-restoration-baseline.json"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bounded_file(parent: Path, name: str) -> Path:
    """Never follow a pack manifest outside its own immutable artifact."""
    path = (parent / name).resolve()
    if parent.resolve() not in path.parents or not path.is_file():
        raise ValueError(f"missing/out-of-pack artifact: {name!r}")
    return path


def check_pack(path: Path, spec: dict) -> dict:
    lock = json.loads(bounded_file(path, "pack.lock.json").read_text())
    receipt = json.loads(bounded_file(path, "firmware.receipt.json").read_text())
    if lock.get("target") != "fd6818b" or receipt.get("target") != "fd6818b":
        raise ValueError("reference firmware must be FD6818B; do not cross-flash chip IDs")
    if lock.get("packs") != spec["reference_packs"] or receipt.get("packs") != spec["reference_packs"]:
        raise ValueError("reference pack graph changed")
    if [x.get("name") for x in lock["modules"]] != spec["reference_modules"]:
        raise ValueError("missing or unexpected reference modules")
    fw = bounded_file(path, lock["firmware"]["path"])
    used = fw.stat().st_size
    if (used != lock["firmware"]["bytes"] or used != receipt["firmware_bytes"]
        or digest(fw) != lock["firmware"]["sha256"]
        or digest(fw) != receipt["firmware_sha256"]):
        raise ValueError("K6 firmware checksum/size mismatch")
    budget = lock["flash_budget"]
    if (not budget["pass"] or budget["used"] != used
        or budget["limit"] != 122880
        or budget["remaining"] != 122880 - used
        or budget["remaining"] < spec["minimum_flash_free_bytes"]):
        raise ValueError("K6 firmware exceeded flash/headroom gate")
    if lock["install"]["automatic"] or lock["firmware"]["capabilities_verified"]:
        raise ValueError("non-attested build cannot claim physical install readiness")
    if "fd6818b" not in receipt["cargo_features"] or receipt["radio_attested"]:
        raise ValueError("K6 chip feature or physical attestation conflict")
    for module in lock["modules"]:
        code = bounded_file(path, module["path"])
        if digest(code) != module["sha256"] or not 0 < code.stat().st_size < 11776:
            raise ValueError(f"bad K6 module bundle: {module['name']}")
        manifest_path = code.parent / "manifest.json"
        if digest(manifest_path) != module["manifest_sha256"]:
            raise ValueError(f"bad K6 module manifest: {module['name']}")
    for item in lock["storage"]["system_pages"]:
        page = bounded_file(path, item["path"])
        if page.stat().st_size != item["bytes"] or digest(page) != item["sha256"]:
            raise ValueError(f"altered K6 system-page artifact: {item['path']}")
    for attr in ("theme_package", "boot_splash"):
        item = lock[attr]
        if digest(bounded_file(path, item["path"])) != item["sha256"]:
            raise ValueError(f"altered K6 {attr}")
    return {"status": "source-valid", "target": "k6-fd6818b", "bytes": used,
            "free_flash_bytes": budget["remaining"],
            "modules": [item["name"] for item in lock["modules"]],
            "radio_attested": False, "module_install_automatic": False}


def check_catalog(directory: Path, pack: Path, spec: dict) -> dict:
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    from k6_store import find_bundle
    catalog_spec = json.loads((ROOT / "config/flux-catalog.json").read_text())
    archived = set(catalog_spec["archived_local"])
    entries = {}
    if not directory.is_dir():
        raise ValueError("K6 local module catalog is missing; run k6_make_local_catalog.py")
    for folder in sorted(directory.iterdir()):
        if folder.is_dir() and folder.name not in archived and find_bundle(folder):
            entries[folder.name] = folder
    for name in spec["required_catalog_modules"]:
        if name not in entries:
            raise ValueError(f"K6 catalog missing required {name}")
    if len(entries) < spec["minimum_visible_local_catalog_entries"]:
        raise ValueError("K6 local catalog has fewer visible bundles than the reference")
    for name in spec["reference_modules"]:
        expected = digest(bounded_file(pack, f"modules/{name}/module.bin"))
        actual = digest(bounded_file(entries[name], "module.bin"))
        if expected != actual:
            raise ValueError(f"K6 catalog {name} differs from the four-pack build")
    from collections import Counter
    statuses = Counter()
    for name, path in entries.items():
        data = json.loads(bounded_file(path, "manifest.json").read_text())
        if data.get("format") != 1 or not data.get("library"):
            raise ValueError(f"K6 catalog {name} has invalid bundle")
        metadata = catalog_spec["local_metadata"].get(name, {})
        status = metadata.get("status", "unreviewed")
        statuses[status] += 1
        if status in ("wip", "blocked"):
            raise ValueError(f"K6 catalog cannot advertise {name} as ready")
    return {"status": "source-valid", "visible": len(entries),
            "archived_hidden": sorted(archived.intersection(
                {x.name for x in directory.iterdir() if x.is_dir()})),
            "statuses": dict(statuses),
            "required_modules": spec["required_catalog_modules"]}


def check_original(image: Path, receipt_path: Path, spec: dict) -> dict:
    import flux_k6_fd6818_full as original
    receipt = json.loads(receipt_path.read_text())
    if receipt.get("target") != spec["original_target"]:
        raise ValueError("original-K6 image has wrong chip target")
    if receipt.get("packs") != spec["original_packs"]:
        raise ValueError("original-K6 profile changed")
    if (receipt.get("tx_allowed") or receipt.get("fsk_tx_allowed")
        or receipt.get("calibration_writes_allowed")
        or receipt.get("stock_formatting_allowed")
        or receipt.get("hardware_flash_allowed")):
        raise ValueError("original FD6818 flash/TX preservation boundary lost")
    if receipt.get("external_nor_write_range") != spec["original_nor_write_range"]:
        raise ValueError("original FD6818 KUL2 write confinement changed")
    if receipt.get("module_api_level") != spec["original_module_api"]:
        raise ValueError("original K6 module ABI drift")
    if (receipt["image_bytes"] != image.stat().st_size
        or receipt["image_sha256"] != digest(image)
        or receipt["flash_remaining_bytes"] < 512):
        raise ValueError("original K6 firmware hash/resource mismatch")
    stage = receipt_path.parent / "source-evidence"
    evidence = json.loads(bounded_file(stage, "evidence.json").read_text())
    if (evidence.get("schema") != 1 or
        evidence.get("target") != "k6-fd6818" or
        evidence.get("source_pin") != original.AURA_PIN or
        evidence.get("image_sha256") != digest(image) or
        set(evidence.get("files", {})) != set(original.EVIDENCE_FILES)):
        raise ValueError("original K6 source evidence/image identity mismatch")
    for rel in original.EVIDENCE_FILES:
        path = bounded_file(stage, rel)
        if digest(path) != evidence["files"][rel]:
            raise ValueError(f"altered original K6 source evidence: {rel}")
    return {"status": "source-valid", "target": "k6-fd6818",
            "bytes": image.stat().st_size,
            "free_flash_bytes": receipt["flash_remaining_bytes"],
            "module_abi": receipt["module_api_level"],
            "source_evidence": "image-bound-verified",
            "tx_allowed": False, "hardware_flash_allowed": False}


def check_surf_report(report_path: Path, spec: dict) -> dict:
    """Reject any new SURF regression without declaring historical bugs fixed."""
    body = report_path.read_text()
    failures = re.findall(r"^FAILED (tests/\S+)", body, flags=re.MULTILINE)
    known = set(spec["known_surf_failures"])
    unknown = sorted(set(failures) - known)
    if unknown:
        raise ValueError("new K6 regression failures: " + ", ".join(unknown))
    if len(failures) != len(set(failures)):
        raise ValueError("duplicate/ambiguous pytest failure IDs")
    totals = re.findall(
        r"(?:([0-9]+) failed, )?([0-9]+) passed(?: in |,|$)",
        body, flags=re.MULTILINE)
    if not totals:
        raise ValueError("no parseable complete K6 pytest summary")
    nfailed, npassed = totals[-1]
    failed, passed = int(nfailed or 0), int(npassed)
    if failed != len(failures) or passed + failed < 43:
        raise ValueError("incomplete or inconsistent K6 SURF regression report")
    # Once historical failures have been corrected, DO NOT quietly
    # whitelist their recurrence. The maintained reference is zero
    # failing SURF tests from here forward, not the old 130/4 split.
    max_fails = int(spec.get("max_allowed_surf_failures", 0))
    if failed > max_fails:
        raise ValueError(f"K6 SURF regression budget exceeded: {failed} "
                         f"failures (allowed {max_fails}): {failures}")
    return {"passed": passed, "failed": failed,
            "known_surf_failures_still_failing": failures,
            "new_failures": [], "all_surf_regressions_resolved": failed == 0}


def check_live_reference(spec: dict, host_cli: Path = ROOT / "tools/k6_live.py",
                         candidate_image: Path | None = None) -> dict:
    """Inventory host commands and candidate image signatures without radio I/O.

    The observed feature list is from the physical B-chip reference.
    Binary signatures are only negative feature evidence: their *absence*
    proves this linked image cannot implement the observed command
    framing; their presence NEVER certifies a functioning service.
    """
    reference = spec["live_reference"]
    tree = ast.parse(host_cli.read_text())
    commands = {node.args[0].value for node in ast.walk(tree)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "add_parser" and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)}
    # The current CLI generates two explicit action parsers in one for-loop:
    # for name in ("install-module", "remove-module"): sub.add_parser(name)
    # A literal-call-only scanner misses both despite their real presence.
    for node in ast.walk(tree):
        if not (isinstance(node, ast.For)
                and isinstance(node.target, ast.Name)
                and isinstance(node.iter, (ast.Tuple, ast.List))
                and all(isinstance(el, ast.Constant) and isinstance(el.value, str)
                        for el in node.iter.elts)):
            continue
        if any(isinstance(call, ast.Call)
               and isinstance(call.func, ast.Attribute)
               and call.func.attr == "add_parser"
               and call.args
               and isinstance(call.args[0], ast.Name)
               and call.args[0].id == node.target.id
               for statement in node.body for call in ast.walk(statement)):
            commands.update(el.value for el in node.iter.elts)
    missing = sorted(set(reference["required_host_commands"]) - commands)
    signatures = {"live_v1_framing": b"FLXLV1",
                  "capability_record": b"FLCP",
                  "lcd_snapshot_record": b"FLSC"}
    evidence = None
    if candidate_image is not None:
        linked = candidate_image.read_bytes()
        evidence = {name: marker in linked for name, marker in signatures.items()}
    return {"reference_build_id": reference["observed_build_id"],
            "required_firmware_features": reference["required_features"],
            "candidate_binary_signatures": evidence,
            "candidate_missing_binary_signatures": (
                sorted(name for name, present in evidence.items() if not present)
                if evidence is not None else None),
            "core_flash_promotion_allowed": False,
            "missing_host_commands": missing,
            "host_command_inventory_complete": not missing,
            "candidate_firmware_capabilities_verified": False,
            "status": "host-command-gap" if missing else "candidate-evidence-pending"}


def audit(pack: Path, catalog: Path, original_image: Path,
          original_receipt: Path, spec_path: Path = SPEC,
          surf_results: Path | None = None) -> dict:
    spec = json.loads(spec_path.read_text())
    if spec.get("format") != 1:
        raise ValueError("unknown restoration contract version")
    b = check_pack(pack, spec)
    c = check_catalog(catalog, pack, spec)
    o = check_original(original_image, original_receipt, spec)
    surf = check_surf_report(surf_results,spec) if surf_results else None
    live = check_live_reference(spec, candidate_image=pack / "firmware.bin")
    return {
        "schema": 1,
        "project": spec["project"],
        "fd6818b_build": b,
        "fd6818b_catalog": c,
        "original_fd6818_build": o,
        "artifact_integrity_verified": True,
        "source_baseline_preserved": False,  # live reference parity is not yet established
        "live_reference": live,
        "surf_regression_report": surf,
        # These are deliberately not guessed from compilation/fixtures:
        "known_surf_regressions": spec["known_surf_failures"],
        "outstanding_physical_acceptance": spec["physical_reference_acceptance"],
        "k6_physical_restoration_verified": False,
        "uv21_rollout_unlocked": False,
        "radios_contacted": False,
        "flash_writes": False,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pack", type=Path, required=True,
                   help="prebuilt FD6818B Base+Scan+Designer+Data pack")
    p.add_argument("--catalog", type=Path, default=ROOT / "local-modules")
    p.add_argument("--original-image", type=Path,
                   default=ROOT / "firmware/k6-aura/out-fd6818/flux-fd6818.bin")
    p.add_argument("--original-receipt", type=Path,
                   default=ROOT / "firmware/k6-aura/out-fd6818/full-build-receipt.json")
    p.add_argument("--surf-results", type=Path,
                   help="completed K6 pytest output; rejects new SURF failures")
    args = p.parse_args(argv)
    try:
        report = audit(args.pack, args.catalog, args.original_image,
                       args.original_receipt, surf_results=args.surf_results)
    except (KeyError, OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        p.error(str(exc))
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
