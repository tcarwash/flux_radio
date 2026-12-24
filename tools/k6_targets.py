#!/usr/bin/env python3
"""Target registry loader and validator for Flux multi-radio parity."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TARGETS = ROOT / "config" / "k6-targets.json"
VALID_STATUSES = {"experimental", "planned", "supported"}
VALID_FORMATS = {"1bpp", "rgb565"}
PACK_REQUIRED_CAPABILITIES = {
    "base": ("txdog", "spilib"),
    "scan": ("txdog", "spilib"),
    "designer": ("spilib",),
    "data": ("fsk_raw", "spilib"),
    "sotto": ("fsk_raw", "spilib"),
    "ota": ("spilib",),
    "ssb": ("txdog", "spilib", "ssb_tx"),
    "sotto-tx": ("txdog", "spilib", "ssb_tx"),
}


def load_targets(path: Path = DEFAULT_TARGETS) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    targets = data.get("targets")
    if not isinstance(targets, dict) or not targets:
        raise ValueError("k6-targets.json must define a non-empty 'targets' object")
    default_id = data.get("default_target")
    if default_id not in targets:
        raise ValueError(f"default_target {default_id!r} not found in targets")
    for tid, spec in targets.items():
        if spec.get("status") not in VALID_STATUSES:
            raise ValueError(f"target {tid} has invalid status {spec.get('status')!r}")
        disp = spec.get("display") or {}
        if disp.get("format") not in VALID_FORMATS:
            raise ValueError(f"target {tid} has invalid display format {disp.get('format')!r}")
        if int(disp.get("width", 0)) <= 0 or int(disp.get("height", 0)) <= 0:
            raise ValueError(f"target {tid} must have positive display dimensions")
    return data


def resolve_target(name: str | None = None, path: Path = DEFAULT_TARGETS) -> tuple[str, dict]:
    data = load_targets(path)
    targets = data["targets"]
    if not name:
        tid = data["default_target"]
        return tid, targets[tid]
    key = name.strip().lower()
    for tid, spec in targets.items():
        if tid.lower() == key or key in [a.lower() for a in spec.get("aliases", [])]:
            return tid, spec
    raise KeyError(f"unknown Flux hardware target: {name!r}")


def supports_capabilities(target_spec: dict, required: list[str] | tuple[str, ...]) -> tuple[bool, list[str]]:
    have = set(target_spec.get("capabilities", []))
    missing = [cap for cap in required if cap not in have]
    return len(missing) == 0, missing


def check_packs_for_target(target_name: str | None, packs: list[str] | tuple[str, ...],
                           path: Path = DEFAULT_TARGETS) -> tuple[str, dict]:
    tid, spec = resolve_target(target_name, path)
    required: list[str] = []
    for pack in packs:
        for cap in PACK_REQUIRED_CAPABILITIES.get(pack, ()):
            if cap not in required:
                required.append(cap)
    ok, missing = supports_capabilities(spec, required)
    if not ok:
        raise ValueError(f"target {tid!r} lacks required capabilities for {list(packs)}: {', '.join(missing)}")
    return tid, spec


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--spec", type=Path, default=DEFAULT_TARGETS)
    p.add_argument("--target", help="target ID or alias")
    p.add_argument("--json", action="store_true", help="emit JSON output")
    args = p.parse_args(argv)
    if args.target:
        tid, spec = resolve_target(args.target, args.spec)
        payload = {"target_id": tid, **spec}
    else:
        payload = load_targets(args.spec)
    if args.json:
        print(json.dumps(payload, indent=2))
    elif args.target:
        disp = payload["display"]
        print(f"{payload['target_id']} ({payload['status']}): {payload['display_name']}")
        print(f"  RF: {payload['rf_chip']} ({payload['rf_chip_id']})  MCU: {payload['mcu']}")
        print(f"  Display: {disp['width']}x{disp['height']} {disp['format']} color={disp['color']}")
        print(f"  Capabilities: {', '.join(payload.get('capabilities', []))}")
    else:
        for tid, spec in payload["targets"].items():
            mark = "*" if tid == payload["default_target"] else " "
            disp = spec["display"]
            print(f"{mark} {tid:14s} [{spec['status']:12s}] {disp['width']}x{disp['height']} {disp['format']:6s} {spec['display_name']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
