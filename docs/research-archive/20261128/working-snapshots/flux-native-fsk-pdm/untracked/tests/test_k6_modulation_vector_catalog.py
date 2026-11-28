"""Modulation-vector inventory reproducibility, path links and evidence invariants."""
from pathlib import Path
import hashlib
import json
import re

import pytest

ROOT=Path(__file__).resolve().parents[1]
DOC=ROOT/"docs/k6-modulation-vector-catalog-20261122.md"
BENCH=Path.home()/"flux-bench/tx-injection-20261122/tone-oscillator"


def test_catalog_referenced_research_docs_exist():
    content=DOC.read_text()
    paths=re.findall(r'\]\(([^)]+\.md)\)',content)
    assert len(paths)>=15
    for path in paths:
        assert (DOC.parent/path).exists(),path


def test_catalog_distinguishes_physical_and_offline_claims():
    content=DOC.read_text()
    for essential in (
        "TX-15U","TX-15V","TX-15W","TX-17C",
        "TX-20","TX-21","TX-23",
        "B physical negative","B physical positive",
        "recovered FM discriminator AUDIO phase",
        "complex RF carrier phase","arbitrary",
        "no state re-latch", "pilot", "heldout",
    ):
        assert essential.lower() in content.lower(),essential


@pytest.mark.parametrize("study,run,suffix,positive",[
    ("tx17c-pll-lowword", "01","-frequency-v1.json",False),
    ("tx17c-pll-lowword", "02","-frequency-v1.json",False),
    ("tx15v-gate", "01","-phase-v1.json",True),
    ("tx15v-gate", "02","-phase-v1.json",True),
    ("tx15w-gain", "01","-gain-v1.json",True),
    ("tx15w-gain", "02","-gain-v1.json",True),
])
def test_physical_archives_are_saved_and_restoration_receipted(
        study,run,suffix,positive):
    stem=f"{study}-1-run{run}"
    raw=BENCH/(stem+".npy")
    receipt=BENCH/(stem+".json")
    report=BENCH/(stem+suffix)
    if not (raw.exists() and receipt.exists() and report.exists()):
        pytest.skip("physical external archive not mounted")
    tx=json.loads(receipt.read_text())["hardware_lab_transaction"]
    analysis=json.loads(report.read_text())
    source_sha=hashlib.sha256(raw.read_bytes()).hexdigest()
    captured=analysis.get("source_iq_sha256")
    if captured is None:captured=analysis.get("raw_rf_iq_sha256")
    assert captured==source_sha
    assert tx["transmission_confirmed_by_firmware"]
    assert tx["original_module_restored"]
    assert tx["original_radio_frequency_restored"]
    assert tx["original_slot_fingerprint"]["code_sha256"]==(
        "6580529c1ba552dfb9db795ce05d629ad5ac7da95231acab2bda92b349ece522")
    assert not tx["final_radio_status"]["transmitting"]
    if study=="tx17c-pll-lowword":
        assert analysis["no_immediate_latch_detected"]
        assert not analysis["immediate_synth_frequency_response_confirmed"]
    elif study=="tx15v-gate":
        gate=analysis["gate_phase"]
        assert gate["phase_model_qualified"]
        assert gate["best_model_exploratory_label"]=="free_running"
    else:
        gain=analysis["score"]
        assert gain["qualifies_as_phase_preserving_monotonic_gain"]
        assert gain["postpilot_control_phase_rms_deg"]<1.0
