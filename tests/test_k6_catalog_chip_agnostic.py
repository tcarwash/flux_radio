"""Tests for chip-agnostic K6 handling, radio naming, and UV-21 area in Catalog."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import k6_store
from k6_radio_discovery import detect_k6_chip_target


def test_detect_k6_chip_target_resolves_0x4819_and_0x4829():
    assert detect_k6_chip_target("", info={"chip": "0x4819"}) == "k6-fd6818"
    assert detect_k6_chip_target("", info={"protocol": 2}) == "k6-fd6818"
    assert detect_k6_chip_target("", info={"chip": "0x4829", "protocol": 5}) == "k6-fd6818b"
    assert detect_k6_chip_target("", info={}) == "k6-fd6818b"


def test_catalog_chip_agnostic_k6_gating_and_naming(tmp_path):
    app = k6_store.create_app()
    app.config["TESTING"] = True
    app.config["device_settings_path"] = tmp_path / "device-settings.json"
    client = app.test_client()

    # Rename and select an OrangeK6 (protocol 2 -> k6-fd6818)
    r_name = client.post("/api/radios/rename", json={"id": "2bbaa2ec:04", "name": "Orange K6"})
    assert r_name.status_code == 200
    r_sel = client.post(
        "/api/radios/select",
        json={"port": "/dev/ttyACM1", "family": "k6", "id": "2bbaa2ec:04", "protocol": 2},
    )
    assert r_sel.status_code == 200
    body = r_sel.get_json()
    assert body["k6_target"] == "k6-fd6818"
    assert body["active"]["radio_name"] == "Orange K6"

    # Data/FSK pack is automatically marked unavailable for 0x4819
    r_prof = client.post("/profiles", data={"pack": ["data"], "theme": "flux", "tx_profile": "ce"})
    assert r_prof.status_code == 400

    # Standard packs (scan, designer) work identically without chip selection
    r_ok = client.post("/profiles", data={"pack": ["scan", "designer"], "theme": "flux", "tx_profile": "ce"})
    assert r_ok.status_code == 200

    # Switching to FD6818B (protocol 5) unlocks data pack automatically
    r_sel_b = client.post(
        "/api/radios/select",
        json={"port": "/dev/ttyACM1", "family": "k6", "id": "2bbaa2ec:04", "protocol": 5},
    )
    assert r_sel_b.status_code == 200
    assert r_sel_b.get_json()["k6_target"] == "k6-fd6818b"
    r_ok_b = client.post("/profiles", data={"pack": ["data"], "theme": "flux", "tx_profile": "ce"})
    assert r_ok_b.status_code == 200


def test_uv21_area_and_companion_bridge(tmp_path):
    app = k6_store.create_app()
    app.config["TESTING"] = True
    app.config["device_settings_path"] = tmp_path / "device-settings.json"
    client = app.test_client()

    r_page = client.get("/uv21")
    assert r_page.status_code == 200
    assert b"UV-21 Remote Panel" in r_page.data
    assert b"Installed UV-21 Modules" in r_page.data

    # CSRF-gated POST endpoints reject missing token cleanly
    for endpoint in ("/api/uv21/key", "/api/uv21/format", "/api/uv21/modules/install",
                     "/api/uv21/modules/remove", "/api/uv21/modules/run"):
        res = client.post(endpoint, json={"key": "MENU", "id": 1, "name": "explore"})
        assert res.status_code == 403

    import k6_companion
    bridge = k6_companion.UV21Bridge("/dev/null")
    assert bridge.family == "uv21"
    assert bridge.device == "/dev/null"


def test_catalog_reconfigures_tabs_for_active_uv21(tmp_path):
    app = k6_store.create_app()
    app.config["TESTING"] = True
    app.config["device_settings_path"] = tmp_path / "device-settings.json"
    client = app.test_client()

    # Select a UV-21 radio as active
    r_sel = client.post(
        "/api/radios/select",
        json={"port": "/dev/ttyACM1", "family": "uv21", "id": "e6af84bd:04"},
    )
    assert r_sel.status_code == 200

    # Radio Control reconfigures for UV-21 RGB565 live mode using shared K6 layout
    r_ctrl = client.get("/control")
    assert r_ctrl.status_code == 200
    assert b"128 \xc3\x97 160 RGB565" in r_ctrl.data
    assert b"iq-offline-panel" not in r_ctrl.data

    # Theme Editor reconfigures for UV-21 7-role RGB565 color studio
    r_thm = client.get("/themes")
    assert r_thm.status_code == 200
    assert b"RGB565 Color Roles" in r_thm.data

    # Firmware Builder reconfigures with shared K6 pack-card workflow
    r_prof = client.get("/profiles")
    assert r_prof.status_code == 200
    assert b"SELECT CAPABILITIES" in r_prof.data
    assert b"SURF (Built-in)" in r_prof.data

    # Memories shows UV-21 capability notice
    r_mem = client.get("/memories")
    assert r_mem.status_code == 200
    assert b"K6-only" in r_mem.data

    # UV-21 theme preview & install enforce CSRF and validate hex colors
    with client.session_transaction() as sess:
        token = sess["live_radio_token"]
    r_bad = client.post("/api/uv21/theme/preview", json={"token": token, "colors": ["#000000"]})
    assert r_bad.status_code == 400
    r_no_csrf = client.post("/api/uv21/theme/install", json={"colors": ["#000000"] * 7})
    assert r_no_csrf.status_code == 403


def test_uv21_link_code_comes_from_this_checkout():
    root = ROOT
    for name in ("tools/k6_store.py", "tools/k6_companion.py", "firmware/uv21/build-uv21.sh"):
        assert "flux-uv21-consolidated" not in (root / name).read_text(), name
    script = ("import sys; sys.path.insert(0, sys.argv[1]); import k6_companion, flux_live_serial; "
              "print(flux_live_serial.__file__)")
    out = subprocess.run([sys.executable, "-c", script, str(root / "tools")],
                         capture_output=True, text=True, check=True).stdout.strip()
    assert Path(out) == root / "tools/flux_live_serial.py"
