"""Connect-time capability filtering for K6/Orange K6 and UV-21 catalogs."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def infer_available_caps(
    *,
    abi: str = "K6M",
    rf_chip_id: str | None = None,
    fw_caps: dict[str, Any] | None = None,
    orange_fsk: bool = False,
    orange_fsk_tx: bool = False,
    has_store: bool = True,
) -> set[str]:
    """Derive available capability names from a connect-time probe (fail-closed)."""
    caps: set[str] = set()
    norm_abi = (abi or "").upper()
    chip = (rf_chip_id or "").lower()
    fw = fw_caps or {}

    if norm_abi == "U2M":
        if chip in ("", "0x4829") or fw.get("raw_rf", True):
            caps.add("RAW_RF")
        if fw.get("fsk_rx"):
            caps.add("FSK_RX")
        if fw.get("fsk_tx"):
            caps.add("FSK_TX")
        if fw.get("card_store"):
            caps.add("CARD_STORE")
        return caps

    # K6M family: K6 (0x4829) and Orange K6 (0x4819)
    if fw.get("raw_rf", True):
        caps.add("RAW_RF")
    if fw.get("tx", chip != "0x4819" or orange_fsk_tx):
        caps.add("TX")
    if fw.get("clock", True):
        caps.add("CLOCK")

    if chip == "0x4819":
        if orange_fsk or fw.get("fsk_rx"):
            caps.add("FSK_RX")
        if orange_fsk_tx or fw.get("fsk_tx"):
            caps.add("FSK_TX")
    else:
        if fw.get("fsk_rx", True):
            caps.add("FSK_RX")
        if fw.get("fsk_tx", True):
            caps.add("FSK_TX")

    if fw.get("card_store", has_store):
        caps.add("CARD_STORE")
    return caps


def filter_local_metadata(
    catalog_data: dict[str, Any],
    available_caps: set[str],
) -> dict[str, dict[str, Any]]:
    """Return local_metadata entries whose required_caps are satisfied."""
    meta = catalog_data.get("local_metadata", {})
    return {
        name: entry
        for name, entry in meta.items()
        if set(entry.get("required_caps", [])).issubset(available_caps)
    }


def filter_uv21_modules(
    catalog_data: dict[str, Any],
    available_caps: set[str],
) -> list[dict[str, Any]]:
    """Return UV-21 module entries whose required_caps are satisfied."""
    modules = catalog_data.get("modules", [])
    return [
        mod
        for mod in modules
        if set(mod.get("required_caps", [])).issubset(available_caps)
    ]


def load_filtered_catalog(
    catalog_path: Path | None = None,
    available_caps: set[str] | None = None,
) -> dict[str, Any]:
    """Load and capability-filter either config/flux-catalog.json or a UV-21 catalog."""
    path = catalog_path or (ROOT / "config/flux-catalog.json")
    data = json.loads(path.read_text())
    caps = set() if available_caps is None else set(available_caps)
    if "local_metadata" in data:
        return filter_local_metadata(data, caps)
    if "modules" in data:
        return {m["id"]: m for m in filter_uv21_modules(data, caps)}
    return {}
