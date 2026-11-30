#!/usr/bin/env python3
"""Fail-closed, exact-image offline Flux FD6818B release audit for both profiles.

The standard profile excludes native Inbox; the experimental profile requires
it. Both must execute real compiled hotkey, API27, and virtual-cable tests.
The output is simulator evidence ONLY, never a hardware/signed release.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import k6_firmware_readiness as legacy
from k6_build_identity import image_build_id
from k6_native_inbox_link_gate import SYMBOLS as INBOX_SYMBOLS, gate as inbox_gate
from k6_api27_profile_gate import verify as owner_gate

IMAGE_LIMIT = legacy.IMAGE_LIMIT
MIN_FLASH = legacy.MIN_FLASH
MIN_RAM0 = legacy.MIN_RAM0
MIN_STACK_MARGIN = legacy.MIN_STACK_MARGIN
PROFILES = ("standard", "native-inbox")
CASES = {
    "standard": ("api27_modules", "virtual_cable", "hotkeys"),
    "native-inbox": ("keypad_inbox", "host_packet_failure",
                     "api27_modules", "virtual_cable", "hotkeys"),
}


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def verify_hotkeys(result: dict) -> dict:
    """Reject vacuous/partial fixture results and changed simulated SPI."""
    require(isinstance(result, dict) and result.get("passed") is True
            and result.get("no_physical_hardware") is True
            and result.get("no_radio_tx") is True,
            "hotkeys: missing full-board, virtual-only pass")
    cases = result.get("cases")
    expected = ("band-default", "band-scan", "side1", "menu", "band-missing")
    require(isinstance(cases, list)
            and tuple(case.get("case") for case in cases if isinstance(case, dict)) == expected
            and len(cases) == len(expected), "hotkeys: incomplete compiled key scenarios")
    for case in cases:
        counts = case.get("counts")
        require(case.get("passed") is True
                and case.get("virtual_spi_unchanged") is True
                and isinstance(counts, dict)
                and all(type(counts.get(k)) is int and counts[k] >= 0
                        for k in ("run", "surf", "scan", "native", "side")),
                "hotkeys: missing dispatch counts or SPI safety")
        name = case["case"]
        if name == "band-scan":
            require(counts["scan"] >= 1 and counts["run"] == 0
                    and counts["surf"] == 0 and case.get("module_return") is None,
                    "hotkeys: custom BAND bypassed assignment")
        elif name == "band-missing":
            require(counts["run"] == counts["surf"] == counts["scan"] == counts["side"] == 0
                    and case.get("module_return") is None,
                    "hotkeys: uninstalled SURF was dispatched")
        else:
            require(counts["run"] == 1 and case.get("module_return") == 73,
                    "hotkeys: unexpected module dispatch")
            if name == "band-default":
                require(counts["surf"] >= 1, "hotkeys: default BAND did not launch SURF")
            if name == "side1":
                require(counts["side"] >= 1, "hotkeys: SIDE1 binding was bypassed")
    return {"passed": True, "cases": list(expected), "virtual_spi_unchanged": True}


def verify_case(name: str, result: dict) -> dict:
    if name == "hotkeys":
        return verify_hotkeys(result)
    return legacy.verify_case(name, result)


def run_case(name: str, image: Path, elf: Path) -> dict:
    if name == "hotkeys":
        command = [sys.executable, str(ROOT / "tools/k6_hotkey_fullboard.py"),
                   str(image), str(elf)]
        try:
            proc = subprocess.run(command, cwd=ROOT, text=True,
                                  capture_output=True, stdin=subprocess.DEVNULL,
                                  timeout=170, check=False)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("hotkeys: simulator timeout") from exc
        require(proc.returncode == 0,
                f"hotkeys: simulator failed (rc={proc.returncode}): {proc.stderr[-1000:]}")
        try:
            return json.loads(proc.stdout)
        except ValueError as exc:
            raise ValueError("hotkeys: simulator output is not JSON") from exc
    return legacy.run_simulation(name, image, elf)


def _symbol_names(nm: str) -> list[str]:
    return [parts[-1] for row in nm.splitlines()
            if len(parts := row.split()) == 4]


def audit(image: Path, elf: Path, expected_sha256: str, profile: str, *,
          runner=run_case, gate_fn=None, nm_text: str | None = None) -> dict:
    require(profile in PROFILES, "Unknown release profile")
    require(bool(re.fullmatch(r"[0-9a-f]{64}", expected_sha256)),
            "Expected SHA-256 must be 64 lowercase hex digits")
    image, elf = Path(image), Path(elf)
    require(image.is_file() and elf.is_file(), "Missing image or linked ELF")
    raw = image.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    require(sha == expected_sha256, "Image checksum changed: refusing stale artifact")
    require(0 < len(raw) <= IMAGE_LIMIT, "Flash image size invalid")
    with TemporaryDirectory(prefix="flux-dual-rc-elf-") as directory:
        extracted = Path(directory) / "elf.bin"
        subprocess.run(["llvm-objcopy", "-O", "binary", str(elf), str(extracted)],
                       check=True, stdout=subprocess.DEVNULL, timeout=20)
        require(extracted.read_bytes() == raw,
                "ELF does not correspond byte-for-byte to image")

    names = _symbol_names(nm_text if nm_text is not None else
                          subprocess.check_output(["llvm-nm", "-S", str(elf)], text=True))
    if profile == "standard":
        present = sorted(set(INBOX_SYMBOLS).intersection(names))
        require(not present,
                f"Standard image unexpectedly linked native Inbox: {', '.join(present)}")
    else:
        absent = [name for name in INBOX_SYMBOLS if names.count(name) != 1]
        require(not absent, f"Native Inbox symbols absent or duplicated: {', '.join(absent)}")

    if gate_fn is not None:
        link = gate_fn(elf, image)
    elif profile == "standard":
        link = owner_gate(elf, image, expected_owner="rust")
    else:
        link = inbox_gate(elf, image)
    layout = link.get("layout", {})
    require(link.get("allowed") is True
            and link.get("mailbox_owner_count") == 1
            and link.get("resident_bytes") == (708 if profile == "standard" else 976)
            and link.get("api27_callbacks") == 6
            and link.get("flash_bytes") == len(raw)
            and link.get("flash_free") == IMAGE_LIMIT - len(raw)
            and link["flash_free"] >= MIN_FLASH
            and layout.get("arena_bytes") in (11776, 12800)
            and type(layout.get("ram0_free")) is int
            and layout["ram0_free"] >= MIN_RAM0
            and type(layout.get("stack_reservation")) is int
            and layout["stack_reservation"] >= 4096
            and (profile != "native-inbox" or link.get("native_inbox") is True),
            "ELF shared-owner/flash/RAM0/stack or Inbox profile gate failed")

    checks = {}
    for name in CASES[profile]:
        checks[name] = verify_case(name, runner(name, image, elf))
    hardware = list(legacy.HARDWARE_GATES)
    if profile == "standard":
        hardware = [item for item in hardware if not item.startswith("Native inbox")]
    return {
        "format": "flux-fd6818b-dual-profile-rc-audit-v1",
        "profile": profile,
        "image_sha256": sha,
        "image_bytes": len(raw),
        "build_id": image_build_id(raw),
        "flash_free_bytes": link["flash_free"],
        "ram0_free_bytes": layout["ram0_free"],
        "module_arena_bytes": layout["arena_bytes"],
        "reserved_main_stack_bytes": layout["stack_reservation"],
        "linked_api27_callbacks": link["api27_callbacks"],
        "native_inbox_linked": profile == "native-inbox",
        "emulator_checks": checks,
        "simulator_qualified": True,
        "module_signing_qualified": False,
        "hardware_qualified": False,
        "release_ready": False,
        "physical_verification_required": hardware,
        "not_proven_by_this_audit": [
            "signed modules or key identity", "real ISR/stack/PTT watchdog timing",
            "RF behavior", "physical SPI endurance and power-cycle recovery",
            "Sotto/codec API28-31",
        ],
    }


def cli(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--profile", choices=PROFILES, required=True)
    ap.add_argument("--image", type=Path, required=True)
    ap.add_argument("--elf", type=Path, required=True)
    ap.add_argument("--expected-sha256", required=True)
    ap.add_argument("--out", type=Path, help="JSON evidence path (not a firmware image)")
    args = ap.parse_args(argv)
    try:
        result = audit(args.image, args.elf, args.expected_sha256, args.profile)
    except (ValueError, OSError, subprocess.SubprocessError, AssertionError) as exc:
        print(json.dumps({"simulator_qualified": False, "release_ready": False,
                          "error": str(exc)}, indent=2))
        return 2
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
