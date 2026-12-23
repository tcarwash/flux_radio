"""Offline-only preflash artifact audit regression checks."""
from pathlib import Path
import subprocess
import pytest

from tools.k6_gp0_pga_preflash_gate import gate,EXPECTED_GP0_IMAGE_BUILD,EXPECTED_ROLLBACK_BUILD


def test_missing_artifacts_fail_closed(tmp_path):
    p=tmp_path/"missing"
    with pytest.raises(RuntimeError,match="Missing prerequisite"):
        gate(*([p]*9))


def test_no_runtime_radio_actions_are_available():
    source=(Path(__file__).resolve().parents[1]/"tools/k6_gp0_pga_preflash_gate.py").read_text()
    assert "automated_flash_authorized" in source
    assert '"automated_flash_authorized":False' in source
    assert "subprocess.run([\"llvm-objcopy\"" in source
    for forbidden in ("serial.Serial(", "LiveLink(", "boot_flash(", "HID_PTT(", "flash(port,"):
        assert forbidden not in source


def test_pinned_build_id_pair_cannot_be_identical():
    assert EXPECTED_GP0_IMAGE_BUILD=="e966028bfd0b617e"
    assert EXPECTED_ROLLBACK_BUILD=="d51e645b7196bbc0"
    assert EXPECTED_GP0_IMAGE_BUILD!=EXPECTED_ROLLBACK_BUILD


def test_preflash_rejects_unexpected_image_size_before_other_artifacts(tmp_path,monkeypatch):
    import tools.k6_gp0_pga_preflash_gate as g
    paths=[tmp_path/str(n) for n in range(9)]
    for p in paths:p.write_bytes(b"invalid")
    monkeypatch.setattr(g,"image_build_id",lambda raw: EXPECTED_GP0_IMAGE_BUILD if raw==b"invalid" else "error")
    # Reject clearly invalid firmware size before any SPI or hardware checks.
    with pytest.raises(RuntimeError,match="too large or unexpectedly small"):
        g.gate(*paths)


def test_preflash_report_must_not_grant_unattended_flash():
    import inspect
    s=inspect.getsource(gate)
    assert '"automated_flash_authorized":False' in s
    assert '"attended_flash_review_possible":True' in s
    assert '"physical_attended_bootloader_recovery_required":True' in s
