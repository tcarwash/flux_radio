"""Versioned cross-platform *design source*, never a native radio theme.

K6T remains the only installable Designer theme binary in the current
toolchain. This model preserves its source token and stores semantic RGB
color roles for future target adapters. UV-21 currently previews the
responsive layout, but has no validated Designer install adapter.

No radio, signing key, firmware or filesystem writes.
SPDX-License-Identifier: MIT
"""
from __future__ import annotations
import json
import re
from k6_feature_packs import validate_theme

KIND = "flux-responsive-theme-design"
VERSION = 1
TARGETS = ("k6-fd6818b", "k6-fd6818", "uv21")
ROLES = ("background", "foreground", "accent", "muted", "signal", "waterfall", "warning")
DEFAULT_PALETTE = {
    "background": "#101d25",
    "foreground": "#e4f3e7",
    "accent": "#71dcbb",
    "muted": "#809baa",
    "signal": "#ffc47a",
    "waterfall": "#587ece",
    "warning": "#ff7777",
}
MAX_BYTES = 65536


def validate_palette(palette):
    if not isinstance(palette, dict) or set(palette) != set(ROLES):
        raise ValueError("theme color roles must match the semantic palette")
    if any(not isinstance(v, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", v)
           for v in palette.values()):
        raise ValueError("theme colors must be 6-digit RGB hex values")
    # Canonicalize to lowercase; semantic meaning stays in role names.
    return {role: palette[role].lower() for role in ROLES}


def build_design(token, palette, name=""):
    validate_theme(token)
    if not isinstance(name, str) or len(name) > 40 or any(ord(c) < 32 for c in name):
        raise ValueError("theme name must be 40 printable characters or fewer")
    return {
        "kind": KIND,
        "schema": VERSION,
        "name": name,
        "source": {
            "k6_theme": token,
            "format": "K6T-source-token",
            "layout": "relative-semantic-anchors-v1",
        },
        "palette": validate_palette(palette),
        "preview_targets": list(TARGETS),
        "native_installable": False,
        "signed": False,
        "physical_tested": False,
        "note": ("Design-source export only. K6 native .fluxtheme is separate; "
                 "UV-21 has no physical Designer install adapter yet."),
    }


def parse_design(data):
    if isinstance(data, (bytes, bytearray)):
        if len(data) > MAX_BYTES:
            raise ValueError("design exceeds 64 KiB")
        data = json.loads(data.decode("utf-8"))
    if not isinstance(data, dict) or set(data) != {
        "kind", "schema", "name", "source", "palette", "preview_targets",
        "native_installable", "signed", "physical_tested", "note"
    }:
        raise ValueError("unsupported portable theme design structure")
    if (data["kind"] != KIND or type(data["schema"]) is not int
        or data["schema"] != VERSION or
        type(data["native_installable"]) is not bool or data["native_installable"] or
        type(data["signed"]) is not bool or data["signed"] or
        type(data["physical_tested"]) is not bool or data["physical_tested"] or
        data["preview_targets"] != list(TARGETS) or
        not isinstance(data["source"], dict) or set(data["source"]) != {
            "k6_theme", "format", "layout"
        } or data["source"]["format"] != "K6T-source-token" or
        data["source"]["layout"] != "relative-semantic-anchors-v1"):
        raise ValueError("portable theme design version/targets or safety fields invalid")
    result = build_design(data["source"]["k6_theme"], data["palette"], data["name"])
    if data["note"] != result["note"]:
        raise ValueError("portable theme provenance note mismatch")
    return result
