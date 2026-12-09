"""Every curated Flux module gets an explicit UV-21 readiness decision.

No experimental K6 source is marked loadable by a name-based guess.
Tests use repository manifests and read-only source inspection.
"""
import json
import subprocess
import sys
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import flux_module_coverage as audit


def test_catalog_accounts_for_every_source_and_user_facing_module():
    data=audit.inventory()
    assert data["schema"]==1 and data["target"]=="uv21-v006"
    assert data["summary"]=={
        "curated_count":33,
        "k6_source_count":156,
        "portable_native_build_count":3,
        "uv21_original_catalog_count":3,
        "curated_bounded_port_count":1,
        "curated_shared_subset_count":1,
        "curated_not_yet_count":31,
        "unreviewed_research_sources":123,
    }
    curated={m["id"]:m for m in data["curated_modules"]}
    assert curated["rflimits"]["uv21_state"]=="portable-bounded-subset"
    assert curated["rflimits"]["target_module"]=="rflimits"
    assert curated["rxmap"]["uv21_state"]=="shared-policy-subset"
    assert curated["rxmap"]["target_module"]=="rx_survey"
    for name in ("cardlink","explore_scan","aprs","midi","gw","ft8rx","rtls","cwkey"):
        assert curated[name]["uv21_state"]=="needs-adapter"
        assert curated[name]["blocker"]
        assert curated[name]["availability"]=="not-available"
    assert len(data["k6_source_inventory"])==156
    sources={m["id"]:m for m in data["k6_source_inventory"]}
    for module in sources.values():
        assert not module["native_uv21_loadable"]
    for name in ("pfprobe","ramprobe","fdirq","i2sprobe"):
        assert sources[name]["status"]=="research-unreviewed"
        assert sources[name]["source"]=="c/k6/mod/"+name+".c"
    # A static heuristic may miss a risk; absence of an observed risk
    # must NEVER automatically upgrade an unreviewed source to loadable.
    assert "board-mmio-or-dma" in sources["pfprobe"]["risk_evidence"]
    assert sources["cardlink"]["status"]=="curated-reviewed"
    assert "transmit-api" in sources["cwkey"]["risk_evidence"]
    assert "k6-persistent-storage" in sources["rtls"]["risk_evidence"]
    assert not data["physical_tested"]


def test_audit_fails_closed_for_new_catalog_entries(tmp_path,monkeypatch):
    src=json.loads(audit.CATALOG.read_text())
    src["local_metadata"]["mystery"]={
        "title":"Mystery app","source_module":"hello","status":"tested"}
    path=tmp_path/"altered.json"
    path.write_text(json.dumps(src))
    monkeypatch.setattr(audit,"CATALOG",path)
    with pytest.raises(AssertionError,match="not reviewed"):
        audit.inventory()


def test_generated_report_and_unified_cli_are_reproducible():
    data=audit.inventory()
    generated=audit.markdown(data)+"\n"
    assert generated==(ROOT/"docs/flux-uv21-module-coverage.md").read_text()
    cli=json.loads(subprocess.check_output(
        [sys.executable,str(ROOT/"tools/flux.py"),
         "module-coverage","--target","uv21-v006","--format","json"],
        cwd=ROOT,text=True))
    assert cli==data
    summary=json.loads(subprocess.check_output(
        [sys.executable,str(ROOT/"tools/flux.py"),
         "module-coverage","--target","uv21"],
        cwd=ROOT,text=True))
    assert summary==data["summary"]
