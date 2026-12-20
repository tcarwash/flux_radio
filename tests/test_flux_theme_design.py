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
