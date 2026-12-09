"""Hardware target selection and linked-image regression gates."""
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import flux
from k6_flash_policy import TOTAL, flash_bytes


def size_report(path, text=100000, bss=17000, ram0=0):
    path.write_text(f""".vector_table 180 0
.text {text} 180
.rodata 1000 0
.k6_id 24 0
.data 12 0
.bss {bss} 0
.uninit 16 0
.ram0 {ram0} 0
.debug_info 9999999 0
""")
    return path


def test_registry_matches_k6_and_display_profiles():
    reg = flux.targets()
    k6 = flux.build_target("k6-fd6818b")
    assert k6["flash_limit_bytes"] == TOTAL
    assert k6["compiler_target"] == "thumbv6m-none-eabi"
    assert k6["pack_target"] == json.loads((ROOT / "config/k6-feature-packs.json").read_text())["target"]
    displays = json.loads((ROOT / "radios/profiles/devices.json").read_text())["devices"]
    assert k6["display_profile"] in {d["id"] for d in displays}
    assert reg["uv21"]["mcu"] is None
    assert reg["uv380"]["flash_limit_bytes"] == 1024*1024 - 48*1024 - 128*1024


def test_target_dispatch(monkeypatch):
    calls = []
    monkeypatch.setattr(flux.subprocess, "call", lambda cmd, cwd: calls.append((cmd, cwd)) or 0)
    assert flux.main(["build", "--target", "k6-fd6818b", "base", "scan", "--no-iq"]) == 0
    assert calls[0][0][2:] == ["build", "base", "scan", "--no-iq"]
    assert flux.main(["plan", "--target", "k6-fd6818b", "base"]) == 0
    assert calls[1][0][2:] == ["plan", "base"]
    for target in ("uv21", "uv380", "display-lab", "virtual-color-portrait"):
        for verb in ("plan", "build"):
            with pytest.raises(SystemExit) as exc:
                flux.main([verb, "--target", target, "base"])
            assert exc.value.code == 2
    assert len(calls) == 2
    with pytest.raises(SystemExit):
        flux.main(["build", "base"])


def test_size_budget(tmp_path):
    target = flux.build_target("k6-fd6818b")
    baseline = size_report(tmp_path / "before")
    candidate = size_report(tmp_path / "after")
    same = flux.compare_sizes(target, baseline, candidate)
    assert same["pass"] and same["delta"] == {"flash_bytes": 0, "static_ram_bytes": 0}
    assert same["after"]["flash_bytes"] == flash_bytes(candidate.read_text())
    assert same["after"]["static_ram_bytes"] == 17028
    size_report(candidate, text=100001)
    assert not flux.compare_sizes(target, baseline, candidate)["pass"]
    assert flux.compare_sizes(target, baseline, candidate, flash_growth=1)["pass"]
    size_report(candidate, ram0=1)
    assert not flux.compare_sizes(target, baseline, candidate)["pass"]
    assert flux.compare_sizes(target, baseline, candidate, ram_growth=1)["pass"]
    size_report(candidate, text=TOTAL-1216-511)
    assert not flux.compare_sizes(target, baseline, candidate, flash_growth=TOTAL)["pass"]
    with pytest.raises(ValueError):
        flux.compare_sizes(target, baseline, candidate, min_free=-1)


def test_bad_reports(tmp_path):
    path = tmp_path / "bad"
    path.write_text(".text 1 0\n")
    with pytest.raises(ValueError):
        flux.linked_sizes(path)
    size_report(path)
    with path.open("a") as f:
        f.write(".text 1 0\n")
    with pytest.raises(ValueError):
        flux.linked_sizes(path)
