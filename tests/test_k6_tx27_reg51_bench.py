"""Offline tests for the BOUNDED_TX REG_51 one-shot bench harness.

No hardware, no network, no serial: all tests are pure validation of the
harness CLI/behaviour contract. The supervisor runs only this file.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import k6_tx27_reg51_bench as bench


def test_fixed_frequency_accepted():
    assert bench.validate_frequency(433500000) == 433500000


def test_arbitrary_frequency_refused():
    for hz in (433500001, 433000000, 440850000, 0, -1):
        with pytest.raises(bench.BenchError):
            bench.validate_frequency(hz)


def test_max_tx_ms_bounds():
    assert bench.validate_max_tx_ms(1900) == 1900
    assert bench.validate_max_tx_ms(100) == 100
    for bad in (0, -5, 1901, 5000, True):
        with pytest.raises(bench.BenchError):
            bench.validate_max_tx_ms(bad)


def test_sequence_budget_fits_default_watchdog():
    assert bench.SEQUENCE_BUDGET_MS <= 1900
    bench.check_budget_fits(1900)
    with pytest.raises(bench.BenchError):
        bench.check_budget_fits(100)


def test_cli_defaults_are_bounded(capsys):
    args = bench.parse_args([])
    assert args.frequency_hz == 433500000
    assert args.max_tx_ms <= 1900
    rc = bench.main([])
    assert rc == 0
    out = capsys.readouterr().out
    manifest = json.loads(out[: out.index("}") + 1])
    assert manifest["frequency_hz"] == 433500000
    assert manifest["repeats"] == 1
    assert manifest["repeats_allowed"] is False
    assert manifest["one_shot"] is True


def test_cli_rejects_relaxed_watchdog():
    assert bench.main(["--max-tx-ms", "1901"]) == 2
    assert bench.main(["--max-tx-ms", "5000"]) == 2


def test_cli_rejects_arbitrary_frequency():
    assert bench.main(["--frequency-hz", "440850000"]) == 2


def test_reg51_signed_roundtrip():
    for code in (60, 40, 20, 0, -20, -40, -60):
        assert bench.decode_reg51_signed(bench.reg51_signed(code)) == code


def test_postflight_verification():
    before = {"reg51": 0, "reg08": 0x87FF, "reg52": 5, "reg70": 0,
              "reg71": 0, "vfo_hz": 433500000, "slots": "saved",
              "tx_on": False, "pa_on": False}
    bench.verify_postflight(before, dict(before))
    bad = dict(before)
    bad["reg51"] = 0x8000 | 60
    with pytest.raises(bench.BenchError):
        bench.verify_postflight(before, bad)
    bad2 = dict(before)
    bad2["tx_on"] = True
    with pytest.raises(bench.BenchError):
        bench.verify_postflight(before, bad2)
    bad3 = dict(before)
    bad3["pa_on"] = True
    with pytest.raises(bench.BenchError):
        bench.verify_postflight(before, bad3)


def test_execute_without_confirmations_refused():
    manifest = bench.build_manifest(433500000, 1900)
    args = bench.parse_args([])
    with pytest.raises(bench.BenchError):
        bench.execute_physical(manifest, args)


def test_firmware_source_stays_bounded_and_inert():
    src = Path(__file__).resolve().parents[1] / "c" / "k6" / "mod" / "tx27_reg51_signed_probe.c"
    text = src.read_text(encoding="utf-8")
    assert "#define TX27_BENCH_ENABLE 0" in text
    assert "#define TX27_RF_ENABLE 0" in text
    assert "#define LEASE_MS    1900u" in text
    assert "433500000u" in text
    assert "tx_off()" in text
    assert "tx_pa(0)" in text


def test_executor_cli_has_three_real_stages_and_explicit_confirmation(tmp_path):
    import inspect
    text=inspect.getsource(bench)
    for flag in ("--preflight-only","--run","--verify-only","--prefix",
                 "--dummy-load-confirmed","--operator-lease-confirmed",
                 "--queue-lease-acknowledged","--frequency-hz","--max-tx-ms"):
        assert flag in text, "missing hardware runner interface "+flag
    # A preflight is compile/ABI only and must not need the radio connected.
    assert bench.main(["--preflight-only"]) == 0
    # The same stage must not key the radio without a trusted bench claim.
    assert bench.main(["--run","--prefix",str(tmp_path)]) != 0


def test_hardware_entrypoint_is_not_an_offline_only_stub():
    import inspect
    source=inspect.getsource(bench)
    assert "blocked: no serial/USB device access in this offline session" not in source
    assert "mutate_library(" in source
    assert "run_module(" in source
    assert ("capture_sdr" in source or "capture_iq" in source or "rtlsdr" in source)


def test_reg08_snapshot_and_restore_in_firmware():
    src = Path(__file__).resolve().parents[1] / "c" / "k6" / "mod" / "tx27_reg51_signed_probe.c"
    text = src.read_text(encoding="utf-8")
    assert "old08" in text
    assert "R_DCS_WORD, old08" in text
    assert "api->fd_read(R_DCS_WORD) != old08" in text


def test_armed_build_uses_real_entry_not_guess():
    import inspect
    source = inspect.getsource(bench)
    assert "k6mod.build(" in source


def test_run_with_confirmations_but_no_hardware_fails_closed(tmp_path):
    rc = bench.main(["--run", "--prefix", str(tmp_path),
                     "--dummy-load-confirmed", "--operator-lease-confirmed",
                     "--queue-lease-acknowledged"])
    assert rc != 0
    saved = tmp_path / "report.json"
    if saved.is_file():
        assert json.loads(saved.read_text(encoding="utf-8")).get("verdict") != "PASS"


def test_verify_only_requires_prefix_and_saved_pass(tmp_path):
    assert bench.main(["--verify-only", "--prefix", str(tmp_path)]) != 0


def test_sdr_scoring_rejects_degenerate_evidence():
    import numpy as np
    assert bench.score_captured_iq(np.array([]), 1024000.0)["pass"] is False
    assert bench.score_captured_iq(np.zeros(4096, dtype=np.complex128), 1024000.0)["pass"] is False
    assert bench.score_staircase_fm(np.zeros(102400), 20000.0)["pass"] is False


def test_firmware_returns_exactly_22_literal():
    src = Path(__file__).resolve().parents[1] / "c" / "k6" / "mod" / "tx27_reg51_signed_probe.c"
    text = src.read_text(encoding="utf-8")
    assert "return 22" in text
    assert "return -9" in text


def test_enrolled_build_matches_supervisor_claim():
    assert bench.EXPECTED_BUILD == "339e08a2b77c7679"
    assert bench.EXPECTED_PROTOCOL == 5
    assert bench.EXPECTED_API == 29
    assert bench.EXPECTED_RESULT == 22


def test_sdr_scoring_accepts_clean_synthetic_staircase():
    import numpy as np
    fs = 20000.0
    hz_per_code = 12.0
    segs = [np.zeros(int(0.05 * fs))]
    for code in (60, 40, 20, 0, -20, -40, -60, 60, -60):
        segs.append(np.full(int(0.045 * fs), code * hz_per_code))
    segs.append(np.zeros(int(0.20 * fs)))
    fm = np.concatenate(segs)
    res = bench.score_staircase_fm(fm, fs)
    assert res["pass"] is True
    assert res["monotonic"] is True
