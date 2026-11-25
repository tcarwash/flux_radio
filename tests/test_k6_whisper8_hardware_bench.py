"""Offline CLI contract tests (no hardware touched)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import k6_whisper8_hardware_bench as h  # noqa: E402


def test_fixed_frequency_and_cap():
    assert h.FREQ_HZ == 433500000
    assert h.MAX_TX_MS_CAP == 1900
    assert h.main(["--preflight-only", "--frequency-hz", "446000000"]) == 2
    assert h.main(["--preflight-only", "--max-tx-ms", "1901"]) == 2
    assert h.main([]) == 2  # inert by default: exactly one mode required
    assert h.main(["--preflight-only", "--run"]) == 2  # modes exclusive


def test_no_synthetic_rf_pass(tmp_path):
    # Even fully leased, the offline sandbox must refuse --run, never PASS.
    rc = h.main(["--run", "--prefix", str(tmp_path),
                 "--dummy-load-confirmed", "--operator-lease-confirmed",
                 "--queue-lease-acknowledged",
                 "--frequency-hz", "433500000", "--max-tx-ms", "1800"])
    assert rc == 2


def test_mandatory_literal_flags_exist():
    names = {"--preflight-only", "--run", "--verify-only", "--prefix",
             "--dummy-load-confirmed", "--operator-lease-confirmed",
             "--queue-lease-acknowledged", "--max-tx-ms", "--frequency-hz"}
    opts = {o for a in h.build_parser()._actions for o in a.option_strings}
    assert names <= opts


def test_run_needs_prefix_and_all_leases(tmp_path):
    good = ["--run", "--prefix", str(tmp_path), "--dummy-load-confirmed",
            "--operator-lease-confirmed", "--queue-lease-acknowledged",
            "--frequency-hz", "433500000", "--max-tx-ms", "1900"]
    assert h.main(good) == 2  # offline sandbox: refused, never PASS
    drop = [a for a in good if a != "--dummy-load-confirmed"]
    assert h.main(drop) == 2
    assert h.main(["--run", "--frequency-hz", "433500000"]) == 2  # no prefix
    assert h.main(["--run", "--prefix", "relative",
                   "--dummy-load-confirmed", "--operator-lease-confirmed",
                   "--queue-lease-acknowledged"]) == 2


def test_run_requests_higher_api_launch():
    # Level-3 probe: firmware refuses the launch (error 2
    # "Unsupported command, address or frequency") without it.
    text = Path(h.__file__).read_text()
    assert "allow_higher_api=True" in text
    assert "run_module(TEMP_SLOT, timeout=30.0)" not in text


def test_preflight_offline_touches_no_radio():
    assert h.main(["--preflight-only"]) == 0


def test_verify_only_needs_complete_evidence(tmp_path):
    assert h.main(["--verify-only", "--prefix", str(tmp_path)]) == 2
    (tmp_path / "whisper8_run.json").write_text(json.dumps({
        "tx_off": True, "packed_hashes_ok": True, "vfo_ok": True,
        "sdr": {"verdict": "PASS", "iq_samples": 1024000, "iq_ndim": 1}}))
    assert h.main(["--verify-only", "--prefix", str(tmp_path)]) == 0
    (tmp_path / "whisper8_run.json").write_text(json.dumps({
        "tx_off": True, "packed_hashes_ok": True, "vfo_ok": True,
        "sdr": {"verdict": "PASS", "iq_samples": 0, "iq_ndim": 1}}))
    assert h.main(["--verify-only", "--prefix", str(tmp_path)]) == 2
