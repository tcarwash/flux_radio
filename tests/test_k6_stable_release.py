"""Fail-closed checks for the standard/native-Inbox exact-image release gate."""
from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import k6_stable_release as release
from k6_build_identity import NOTE


def hotkey_result():
    return {
        "passed": True, "no_physical_hardware": True, "no_radio_tx": True,
        "cases": [
            dict(case=name, passed=True, virtual_spi_unchanged=True,
                 counts={"run": 0 if name in ("band-scan", "band-missing") else 1,
                         "surf": 1 if name == "band-default" else 0,
                         "scan": 1 if name == "band-scan" else 0,
                         "native": 0, "side": 1 if name == "side1" else 0},
                 module_return=None if name in ("band-scan", "band-missing") else 73)
            for name in ("band-default", "band-scan", "side1", "menu", "band-missing")
        ],
    }


@pytest.mark.parametrize("mutator", [
    lambda data: data.update(no_radio_tx=False),
    lambda data: data["cases"].pop(),
    lambda data: data["cases"][0].update(virtual_spi_unchanged=False),
    lambda data: data["cases"][1]["counts"].update(run=1),
    lambda data: data["cases"][1]["counts"].update(scan=0),
    lambda data: data["cases"][2]["counts"].update(side=0),
    lambda data: data["cases"][3].update(module_return=0),
    lambda data: data["cases"][0]["counts"].update(surf=0),
    lambda data: data["cases"][4]["counts"].update(surf=1),
])
def test_hotkey_gate_rejects_unsafe_or_partial_pass(mutator):
    good = hotkey_result()
    assert release.verify_hotkeys(good)["passed"]
    bad = hotkey_result()
    mutator(bad)
    with pytest.raises(ValueError, match="hotkeys"):
        release.verify_hotkeys(bad)


def setup_image(tmp_path, monkeypatch):
    image = tmp_path / "image.bin"
    elf = tmp_path / "image.elf"
    elf.write_bytes(b"fake-elf")
    raw = b"\xff" * 64 + NOTE + b"12345678" + b"\xff" * 32
    image.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    real_run = release.subprocess.run

    def fake_run(cmd, **kwargs):
        if cmd[0] == "llvm-objcopy":
            Path(cmd[-1]).write_bytes(raw)
            return subprocess.CompletedProcess(cmd, 0)
        return real_run(cmd, **kwargs)

    monkeypatch.setattr(release.subprocess, "run", fake_run)
    return image, elf, sha, len(raw)


@pytest.mark.parametrize("profile", release.PROFILES)
def test_exact_profile_requires_real_cases_and_never_claims_hardware(
    profile, tmp_path, monkeypatch
):
    image, elf, sha, length = setup_image(tmp_path, monkeypatch)
    from k6_native_inbox_link_gate import SYMBOLS
    names = "\n".join(f"00000000 00000004 T {name}" for name in SYMBOLS)
    link = {
        "allowed": True, "mailbox_owner_count": 1,
        "resident_bytes": (708 if profile == "standard" else 976),
        "api27_callbacks": 6, "flash_bytes": length,
        "flash_free": release.IMAGE_LIMIT - length,
        "native_inbox": profile == "native-inbox",
        "layout": {"arena_bytes": 11776, "ram0_free": 356,
                   "stack_reservation": 5240},
    }
    calls = []

    def runner(name, *_):
        calls.append(name)
        if name == "hotkeys":
            return hotkey_result()
        if name == "api27_modules":
            return {
                "passed": True, "scenarios": [
                    {"scenario": item, "cpu_fault": None, "return_code": code,
                     "main_stack_margin_from_bss": 2624}
                    for item, code in zip(
                        ("host", "kiss", "api27", "afsk", "serialstress", "afskburst"),
                        (42, 0, 27, 0, 64, 0))
                ],
            }
        if name == "virtual_cable":
            return {
                "passed": True, "designer_capability": True,
                "virtual_install": {"readback_match": True},
                "virtual_remove": {"directory_absent": True},
                "main_stack_margin_observed": 2072,
                "cpu_fault": None,
            }
        if name == "keypad_inbox":
            return {
                "passed": True, "initial": [1, 1], "ack": [1, 0],
                "dismissed": [0, 0], "no_spi_mutations": True,
                "no_automatic_ack": True, "calls": {"local": [[1, 1], [1, 4]]},
            }
        if name == "host_packet_failure":
            return {
                "passed": True, "first_failure": [1, 1],
                "after_repeat": [1, 1], "after_success": [1, 1],
                "after_rejection": [2, 2],
                "notice_text": "MODEM UNAVAILABLE", "no_spi_mutation": True,
            }
        raise AssertionError(name)

    nm = names if profile == "native-inbox" else ""
    result = release.audit(image, elf, sha, profile, runner=runner,
                           gate_fn=lambda *_: link, nm_text=nm)
    assert calls == list(release.CASES[profile])
    assert result["profile"] == profile
    assert result["native_inbox_linked"] == (profile == "native-inbox")
    assert result["simulator_qualified"] and not result["hardware_qualified"]
    assert not result["module_signing_qualified"] and not result["release_ready"]
    assert result["build_id"] == b"12345678".hex()
    assert "hotkeys" in result["emulator_checks"]
    assert len(result["physical_verification_required"]) >= 7


def test_profile_symbols_must_match_exact_build(tmp_path, monkeypatch):
    image, elf, sha, length = setup_image(tmp_path, monkeypatch)
    link = {"allowed": True, "mailbox_owner_count": 1, "resident_bytes": 976,
            "api27_callbacks": 6, "flash_bytes": length,
            "flash_free": release.IMAGE_LIMIT - length,
            "layout": {"arena_bytes": 11776, "ram0_free": 356,
                       "stack_reservation": 5240}}
    with pytest.raises(ValueError, match="unexpectedly linked"):
        release.audit(image, elf, sha, "standard", nm_text=
                      "00000000 00000004 T k6_inbox_status", gate_fn=lambda *_: link,
                      runner=lambda *_: None)
    with pytest.raises(ValueError, match="absent or duplicated"):
        release.audit(image, elf, sha, "native-inbox", nm_text="",
                      gate_fn=lambda *_: link, runner=lambda *_: None)
    with pytest.raises(ValueError, match="Unknown release profile"):
        release.audit(image, elf, sha, "maybe", nm_text="")


def test_mismatch_or_insufficient_headroom_never_runs_cases(tmp_path, monkeypatch):
    image, elf, sha, length = setup_image(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="checksum"):
        release.audit(image, elf, "0" * 64, "standard", nm_text="")
    link = {"allowed": True, "mailbox_owner_count": 1, "resident_bytes": 976,
            "api27_callbacks": 6, "flash_bytes": length,
            "flash_free": 10,
            "layout": {"arena_bytes": 11776, "ram0_free": 356,
                       "stack_reservation": 5240}}
    with pytest.raises(ValueError, match="ELF shared-owner"):
        release.audit(image, elf, sha, "standard", nm_text="",
                      gate_fn=lambda *_: link,
                      runner=lambda *_: (_ for _ in ()).throw(AssertionError("ran")))


def test_legacy_inbox_gate_remains_independent():
    assert list(release.CASES["native-inbox"])[:2] == [
        "keypad_inbox", "host_packet_failure"
    ]
    assert "keypad_inbox" not in release.CASES["standard"]
    assert release.CASES["standard"][-1] == "hotkeys"
