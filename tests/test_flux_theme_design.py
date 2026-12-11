"""Portable design-source contract and Catalog routes, no radio writes."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import flux_theme_design as design
import k6_store


def token():
    from k6_feature_packs import THEME_EDITOR_PRESETS
    return THEME_EDITOR_PRESETS["flux"]


def test_portable_palette_validation_and_canonical_roundtrip():
    source = token()
    doc = design.build_design(source, design.DEFAULT_PALETTE, "Portable visual")
    assert doc["source"]["k6_theme"] == source
    assert doc["preview_targets"] == ["k6-fd6818b", "k6-fd6818", "uv21"]
    assert doc["native_installable"] is False
    assert doc["signed"] is False and doc["physical_tested"] is False
    assert design.parse_design(json.dumps(doc).encode()) == doc
    for data, match in [
        ({**doc, "schema": 2}, "version/targets"),
        ({**doc, "native_installable": True}, "version/targets"),
        ({**doc, "signed": True}, "version/targets"),
        ({**doc, "physical_tested": True}, "version/targets"),
        ({**doc, "preview_targets": ["uv21", "k6-fd6818b"]}, "version/targets"),
        ({**doc, "source": {**doc["source"], "k6_theme": "../corrupt"}},
         "firmware theme"),
        ({**doc, "palette": {**doc["palette"], "signal": "javascript:alert(1)"}},
         "RGB hex"),
    ]:
        with pytest.raises(ValueError, match=match):
            design.parse_design(data)
    with pytest.raises(ValueError, match="64 KiB"):
        design.parse_design(b" " * (design.MAX_BYTES + 1))
    with pytest.raises(ValueError, match="semantic palette"):
        design.build_design(source, {"foreground": "#fffddd"})
    with pytest.raises(ValueError, match="name"):
        design.build_design(source, design.DEFAULT_PALETTE, "<script>\n")


def test_theme_studio_profiles_and_portable_routes_preserve_k6_package():
    app = k6_store.create_app()
    client = app.test_client()
    page = client.get("/themes")
    assert page.status_code == 200
    text = page.get_data(as_text=True)
    assert 'data-theme-target="uv21"' in text
    assert 'data-theme-target="k6-fd6818"' in text
    assert 'data-target-preview-screen' in text
    assert 'theme-target-preview.js' in text
    assert '128 × 160' in text
    assert 'K6 native' in text
    assert 'UV-21' in text

    response = client.post("/themes/design/export", data={
        "theme": token(), "palette": json.dumps(design.DEFAULT_PALETTE),
        "name": "Cross-target design"})
    assert response.status_code == 200, response.get_data(as_text=True)
    assert "flux-theme-design" in response.headers["Content-Disposition"]
    payload = response.data
    saved = json.loads(payload)
    assert saved["native_installable"] is False
    from io import BytesIO
    restored = client.post("/themes/design/import", data={
        "design": (BytesIO(payload), "design.fluxdesign.json")})
    assert restored.status_code == 200
    assert restored.json["design"] == saved

    from flux_theme_uart import command_from_palette
    live=client.post("/themes/uv21/live-command",data={
        "theme":token(),"palette":json.dumps(design.DEFAULT_PALETTE)})
    assert live.status_code==200
    assert live.json=={
        "target":"uv21","command":command_from_palette(design.DEFAULT_PALETTE),
        "ram_only":True,"flash_written":False,"native_installable":False}
    assert client.post("/themes/uv21/live-command",data={
        "theme": "not-a-k6-theme", "palette":json.dumps(design.DEFAULT_PALETTE)
    }).status_code==400

    # Existing K6 binary stays a separate, installable K6T artifact.
    k6 = client.post("/themes/export", data={"theme": token(), "name": "K6"})
    assert k6.status_code == 200
    assert k6.data[:3] == b"K6T"
    for bad in [
        {"theme": "../bad", "palette": json.dumps(design.DEFAULT_PALETTE)},
        {"theme": token(), "palette": '{"background":"pink"}'},
    ]:
        assert client.post("/themes/design/export", data=bad).status_code == 400
    wrong = json.loads(payload)
    wrong["native_installable"] = True
    assert client.post("/themes/design/import", data={
        "design": (BytesIO(json.dumps(wrong).encode()), "malicious.json")
    }).status_code == 400


def test_device_profiles_match_actual_hardware_and_display_roles():
    profiles=json.loads((ROOT/"radios/profiles/devices.json").read_text())
    by_id={p["id"]:p for p in profiles["devices"]}
    assert by_id["k6-fd6818b"]["display"]["format"] == "mono1"
    assert by_id["k6-fd6818"]["display"]["width"] == 128
    assert by_id["uv21"]["display"] == {
        "width": 128, "height": 160, "format": "rgb565",
        "cell_w": 6, "cell_h": 10}
    assert set(design.DEFAULT_PALETTE) == set(design.ROLES)


def test_current_designer_export(monkeypatch):
    from k6_theme_package import unpack
    from k6_feature_packs import theme_widgets
    monkeypatch.setenv("K6_THEME_V9_ONLY","1")
    client=k6_store.create_app().test_client()
    r=client.post("/themes/export",data={"theme":token(),"name":"Current"})
    assert r.status_code==200 and r.data[:4]==b"K6T\x09"
    layout,name=unpack(r.data,include_name=True)
    assert name=="Current" and len(theme_widgets(layout))==170
