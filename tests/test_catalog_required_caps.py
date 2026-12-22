"""Verify required_caps metadata and connect-time filtering across catalogs."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def filter_catalog(entries: list[dict], available_caps: set[str]) -> list[str]:
    return [
        e["id"]
        for e in entries
        if set(e.get("required_caps", [])).issubset(available_caps)
    ]


def test_flux_catalog_has_required_caps_and_filters():
    data = json.loads((ROOT / "config/flux-catalog.json").read_text())
    meta = data["local_metadata"]
    assert "cardlink" in meta
    assert set(meta["cardlink"]["required_caps"]) == {"FSK_RX", "FSK_TX", "CARD_STORE"}

    entries = [{"id": k, **v} for k, v in meta.items()]
    rx_only = set(filter_catalog(entries, {"RAW_RF", "FSK_RX"}))
    full_k6 = set(filter_catalog(entries, {"RAW_RF", "TX", "FSK_RX", "FSK_TX", "CARD_STORE"}))
    assert "cardlink" not in rx_only
    assert "cardlink" in full_k6


def test_uv21_catalog_has_required_caps_and_filters():
    data = json.loads((ROOT / "radios/uv21-reference/catalog.json").read_text())
    modules = data["modules"]
    assert all("required_caps" in m and isinstance(m["required_caps"], list) for m in modules)
    assert filter_catalog(modules, set()) == []
    assert set(filter_catalog(modules, {"RAW_RF"})) == {"hello", "apiprobe", "rssimon"}


def test_connect_probe_filters_orange_rx_only_and_uv21():
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    from flux_catalog_filter import infer_available_caps, load_filtered_catalog

    orange_rx_caps = infer_available_caps(
        abi="K6M", rf_chip_id="0x4819", orange_fsk=True, orange_fsk_tx=False
    )
    k6_entries = load_filtered_catalog(ROOT / "config/flux-catalog.json", orange_rx_caps)
    assert "cardlink" not in k6_entries

    orange_tx_caps = infer_available_caps(
        abi="K6M", rf_chip_id="0x4819", orange_fsk=True, orange_fsk_tx=True
    )
    k6_tx_entries = load_filtered_catalog(ROOT / "config/flux-catalog.json", orange_tx_caps)
    assert "cardlink" in k6_tx_entries

    uv21_caps = infer_available_caps(abi="U2M", rf_chip_id="0x4829")
    uv21_entries = load_filtered_catalog(ROOT / "radios/uv21-reference/catalog.json", uv21_caps)
    assert set(uv21_entries.keys()) == {"hello", "apiprobe", "rssimon"}
