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
    original = reg["k6-fd6818"]
    assert original["rf"].startswith("FD6818 (") and original["flash_allowed"] is False
    assert original["builder"] == "k6-original-full-preserve" and original["pack_target"] is None
    assert original["pack_spec"] == "config/k6-feature-packs.json"
    assert original["rx_services_evidence"].startswith("RF-ID-physical; RSSI-physical;")
    assert original["software_status"].startswith("physical-base-scan-designer-data-rx-booted-KUL2-preserved")
    receipt = json.loads((ROOT / "radios/profiles/receipts/k6-fd6818-original-aura.json").read_text())
    assert receipt["target_id"] == "k6-fd6818" and receipt["physical_flash_allowed"] is False
    assert receipt["application_limit_bytes"] - receipt["image_bytes"] == receipt["flash_headroom_bytes"]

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


def test_original_fd6818_build_dispatch(monkeypatch, capsys):
    receipts=[]
    monkeypatch.setattr(flux.k6_full, "build", lambda packs, theme, tx_profile: receipts.append((list(packs), theme, tx_profile)) or {"target": "k6-fd6818", "hardware_flash_allowed": False})
    monkeypatch.setattr(flux.k6_original, "build", lambda: receipts.append("rx-only") or {
        "target": "k6-fd6818", "flash_allowed": False, "image_bytes": 5300,
    })
    assert flux.main(["plan", "--target", "k6-fd6818", "rx-only"]) == 0
    assert flux.main(["build", "--target", "k6-fd6818", "rx-only"]) == 0
    assert flux.main(["plan", "--target", "k6-fd6818", "base"]) == 0
    assert flux.main(["build", "--target", "k6-fd6818", "base"]) == 0
    assert flux.main(["plan", "--target", "k6-fd6818", "scan", "designer"]) == 0
    assert flux.main(["build", "--target", "k6-fd6818", "scan", "designer"]) == 0
    assert flux.main(["plan", "--target", "k6-fd6818", "data"]) == 0
    assert flux.main(["build", "--target", "k6-fd6818", "data"]) == 0
    assert receipts == ["rx-only", (["base"], "flux", "ce"), (["scan", "designer"], "flux", "ce"), (["data"], "flux", "ce")]
    for verb, extra in (
        ("build", ["sotto"]), ("build", ["ota"]),
        ("build", ["rx-only", "--iq"]),
        ("build", ["rx-only", "--sotto"]),
        ("build", ["rx-only", "--output", "/tmp/test.bin"]),
    ):
        with pytest.raises(SystemExit):
            flux.main([verb, "--target", "k6-fd6818", *extra])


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


def test_uv21_reference_dispatch(monkeypatch, capsys):
    from flux_uv21_reference import TARGET
    calls = []
    monkeypatch.setattr(flux.uv21, "build", lambda source, sotto: calls.append((source, sotto)) or {"flash_allowed": False})
    assert flux.main(["build", "--target", TARGET, "--source", "/tmp/reference", "base"]) == 0
    assert calls[-1] == (Path("/tmp/reference"), False)
    assert flux.main(["build", "--target", TARGET, "--source", "/tmp/reference", "base", "--sotto"]) == 0
    assert calls[-1][1] is True
    assert flux.main(["plan", "--target", TARGET, "base"]) == 0
    for args in (["build", "--target", TARGET, "scan"],
                 ["build", "--target", TARGET, "base", "--iq"],
                 ["build", "--target", "k6-fd6818b", "base", "--sotto"]):
        with pytest.raises(SystemExit):
            flux.main(args)
    assert len(calls) == 2


def test_uv21_reference_budget():
    import struct
    from flux_uv21_reference import inspect_image
    image = struct.pack("<II", 0x20004000, 0x08001009) + bytes(8)
    report = ".text 12 134221824\n.data 4 536870912\n.bss 12 536870916\n"
    r = inspect_image(image, report)
    assert r["flash_bytes"] == 16 and r["static_ram_bytes"] == 16
    assert r["flash_allowed"] is False
    with pytest.raises(ValueError):
        inspect_image(bytes(16), report)
    with pytest.raises(ValueError):
        inspect_image(image, report.replace(".bss 12", ".bss 16384"))
