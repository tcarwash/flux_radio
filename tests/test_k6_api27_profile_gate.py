"""Exact ELF ownership tests: ordinary Rust API27 vs native C resident."""
from __future__ import annotations

from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import k6_api27_profile_gate as gate


def rust_symbols(*, size=708, address=0x20004700, extra=""):
    rows = [
        f"{address:08x} {size:08x} B _ZN12fake7K6MB_BUS",
        "20004e00 00000000 B __euninit",
        "20005f00 00000000 B _stack_start",
    ]
    rows += [f"08010000 00000004 T _Rfake_{name}"
             for name in gate.MAILBOX_CALLBACKS]
    rows.append(extra)
    return "\n".join(rows)


def layout():
    return {"arena_base": "0x200017d8", "arena_bytes": 11776,
            "ram0_free": 356, "stack_reservation": 4352}


def install(monkeypatch, nm):
    monkeypatch.setattr(gate.subprocess, "check_output", lambda *_a, **_k: nm)
    monkeypatch.setattr(gate, "ram0_audit", lambda *_a: layout())


def test_rust_owner_708_byte_gate(tmp_path, monkeypatch):
    image = tmp_path / "a.bin"
    image.write_bytes(b"\xff" * 121000)
    install(monkeypatch, rust_symbols())
    result = gate.verify(tmp_path / "a.elf", image, expected_owner="rust")
    assert result["owner"] == "rust"
    assert result["resident_bytes"] == 708
    assert result["api27_callbacks"] == 6
    assert result["flash_free"] == 1880
    assert not result["runtime_stack_qualified"]
    with pytest.raises(ValueError, match="Required C"):
        gate.verify(tmp_path / "a.elf", image, expected_owner="c")


@pytest.mark.parametrize("nm,reason", [
    (rust_symbols(size=707), "size/section"),
    (rust_symbols(address=0x20002000), "overlaps module arena"),
    (rust_symbols(address=0x20004e00), "overlaps reserved main stack"),
    (rust_symbols(extra="20004500 000002c4 B _otherK6MB_BUS"), "exactly one"),
    (rust_symbols(extra="20004500 000003d0 B K6_SHARED_RESIDENT"), "Both C and Rust"),
    (rust_symbols().replace("_Rfake_mod_mb_stage_packet", "_Rfake_wrong"), "callbacks missing"),
])
def test_corrupt_rust_owner_rejected(tmp_path, monkeypatch, nm, reason):
    image = tmp_path / "a.bin"
    image.write_bytes(b"\xff" * 121000)
    install(monkeypatch, nm)
    with pytest.raises(ValueError, match=reason):
        gate.verify(tmp_path / "a.elf", image, expected_owner="rust")


def test_c_owner_routes_to_existing_strict_gate(tmp_path, monkeypatch):
    install(monkeypatch, "20004700 000003d0 B K6_SHARED_RESIDENT")
    monkeypatch.setattr(gate, "verify_shared", lambda *_: {"allowed": True})
    result = gate.verify(tmp_path / "a.elf", tmp_path / "a.bin", expected_owner="c")
    assert result["owner"] == "c"
    with pytest.raises(ValueError, match="Required Rust"):
        gate.verify(tmp_path / "a.elf", tmp_path / "a.bin", expected_owner="rust")
