"""Tests for Flux multi-radio target registry and CLI."""
import json
import subprocess
import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from k6_targets import check_packs_for_target, load_targets, resolve_target, supports_capabilities


def test_targets_registry_loads_and_resolves_aliases():
    data = load_targets()
    assert data["default_target"] == "k6-fd6818b"
    assert set(data["targets"]) >= {"k6-fd6818b", "k6-fd6818", "uv21-generic"}

    tid, spec = resolve_target("uv21")
    assert tid == "uv21-generic"
    assert spec["display"]["color"] is True
    assert spec["display"]["format"] == "rgb565"

    tid_k6, spec_k6 = resolve_target("0x4829" if False else "fd6818b")
    assert tid_k6 == "k6-fd6818b"
    assert spec_k6["rf_chip_id"] == "0x4829"


def test_target_capability_gate():
    _, k6b = resolve_target("k6-fd6818b")
    ok, missing = supports_capabilities(k6b, ["fsk_raw", "txdog"])
    assert ok and missing == []
    ok_color, missing_color = supports_capabilities(k6b, ["color_display"])
    assert not ok_color and missing_color == ["color_display"]


def test_k6_cli_targets_json():
    out = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "k6.py"), "targets", "--target", "uv-21", "--json"],
        capture_output=True, text=True, check=True,
    )
    parsed = json.loads(out.stdout)
    assert parsed["target_id"] == "uv21-generic"
    assert parsed["display"]["color"] is True


def test_build_target_sh_resolves_all_three_radios():
    for target in ("k6-fd6818b", "k6-fd6818", "uv21-generic", "uv21-slim"):
        tid, spec = resolve_target(target)
        assert tid == target
        assert spec["build_script"] is not None
        assert spec["status"] == "experimental"


def test_target_aware_pack_planning_gates():
    tid, _ = check_packs_for_target("k6-fd6818", ["base", "scan", "designer"])
    assert tid == "k6-fd6818"
    with pytest.raises(ValueError, match="fsk_raw"):
        check_packs_for_target("k6-fd6818", ["data"])

    ok_cli = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "k6.py"), "plan", "base", "scan", "--target", "fd6818"],
        capture_output=True, text=True, check=True,
    )
    assert json.loads(ok_cli.stdout)["hardware_target"] == "k6-fd6818"

    bad_cli = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "k6.py"), "plan", "data", "--target", "fd6818"],
        capture_output=True, text=True,
    )
    assert bad_cli.returncode != 0
    assert "fsk_raw" in bad_cli.stderr

    bad_pack_build = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "k6_pack_build.py"), "data", "--target", "fd6818"],
        capture_output=True, text=True,
    )
    assert bad_pack_build.returncode != 0
    assert "fsk_raw" in bad_pack_build.stderr
