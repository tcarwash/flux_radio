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


def _fm_for(order, fs=20000.0, hz_per_code=12.0):
    import numpy as np
    segs = [np.zeros(int(0.05 * fs))]
    for code in order:
        segs.append(np.full(int(0.045 * fs), code * hz_per_code))
    segs.append(np.zeros(int(0.20 * fs)))
    return np.concatenate(segs)


def test_sdr_scoring_rejects_reordered_or_inverted_staircase():
    good = (60, 40, 20, 0, -20, -40, -60, 60, -60)
    assert bench.score_staircase_fm(_fm_for(good), 20000.0)["pass"] is True
    reordered = (60, -40, 20, 0, -20, 40, -60, 60, -60)
    assert bench.score_staircase_fm(_fm_for(reordered), 20000.0)["pass"] is False
    inverted = tuple(-c for c in good)
    assert bench.score_staircase_fm(_fm_for(inverted), 20000.0)["pass"] is False


def test_vfo_pair_requires_enrolled_fm_wide():
    good = [{"hz": 433500000, "mode": "FM", "wide": True},
            {"hz": 144390000, "mode": "FM", "wide": True}]
    assert bench.check_vfo_pair(good) == good
    bads = [
        [{"hz": 433500000, "mode": "FM", "wide": True}],
        [{"hz": 433500000, "mode": "FM", "wide": False},
         {"hz": 144390000, "mode": "FM", "wide": True}],
        [{"hz": 433500000, "mode": "AM", "wide": True},
         {"hz": 144390000, "mode": "FM", "wide": True}],
        [{"hz": 440850000, "mode": "FM", "wide": True},
         {"hz": 144390000, "mode": "FM", "wide": True}],
        [{"hz": 433500000, "mode": "FM"},
         {"hz": 144390000, "mode": "FM", "wide": True}],
        "not-a-pair",
    ]
    for bad in bads:
        with pytest.raises(bench.BenchError):
            bench.check_vfo_pair(bad)


def test_sdr_capture_prefers_supervisor_evidence_offline(tmp_path):
    import numpy as np
    iq = np.arange(2048, dtype=np.float64) + 1j * np.arange(2048, dtype=np.float64)
    np.save(str(tmp_path / "iq.npy"), iq)
    cap = bench.SdrCapture(tmp_path, 433500000)
    assert cap.start() == tmp_path / "iq.npy"
    assert cap.finish() == tmp_path / "iq.npy"
    assert cap.capture_sdr_iq_note() == "supervisor-evidence"
    cap.abort()


def test_supervisor_iq_absent_without_evidence(tmp_path):
    assert bench.supervisor_iq_path(tmp_path) is None


def _saved_report(*, transmitting=False, vfos_after=None):
    pair = [{"hz": 433500000, "mode": "FM", "wide": True},
            {"hz": 144390000, "mode": "FM", "wide": True}]
    after_vfos = pair if vfos_after is None else vfos_after
    return {
        "verdict": "PASS",
        "module_result": {"result": 22, "reports": ["tx27 ok w=53 late=0 pa=1"]},
        "reports": [],
        "before": {"status": {"transmitting": False, "vfos": pair}, "blobs": {}},
        "after": {"status": {"transmitting": transmitting, "vfos": after_vfos},
                  "blobs": {}},
        "sdr": {"pass": True},
    }


def test_verify_only_rejects_tx_left_on(tmp_path):
    (tmp_path / "report.json").write_text(
        json.dumps(_saved_report(transmitting=True)), encoding="utf-8")
    assert bench.main(["--verify-only", "--prefix", str(tmp_path)]) != 0


def test_verify_only_rejects_vfo_change(tmp_path):
    moved = [{"hz": 433500000, "mode": "FM", "wide": True},
             {"hz": 144390001, "mode": "FM", "wide": True}]
    (tmp_path / "report.json").write_text(
        json.dumps(_saved_report(vfos_after=moved)), encoding="utf-8")
    assert bench.main(["--verify-only", "--prefix", str(tmp_path)]) != 0


def test_sdr_start_tries_python_backends_before_binary(tmp_path):
    import inspect
    src = inspect.getsource(bench.SdrCapture.start)
    assert "supervisor_iq_path" in src
    assert "_start_pyrtlsdr" in src
    assert "_start_librtlsdr" in src
    assert "_start_binary" in src
    assert 'no rtl_sdr tool and no prefix/iq.npy' not in src


def test_sdr_start_without_any_backend_fails_closed(tmp_path, monkeypatch):
    cap = bench.SdrCapture(tmp_path, 433500000)
    monkeypatch.setattr(cap, "_start_pyrtlsdr", lambda: False)
    monkeypatch.setattr(cap, "_start_librtlsdr", lambda: False)
    monkeypatch.setattr(cap, "_start_binary", lambda: False)
    with pytest.raises(bench.BenchError, match="RF not qualified"):
        cap.start()


def test_sdr_threaded_abort_never_raises(tmp_path):
    cap = bench.SdrCapture(tmp_path, 433500000)
    cap.abort()
    cap.backend = "pyrtlsdr"
    cap.abort()


def test_verify_only_accepts_consistent_saved_state_offline(tmp_path, monkeypatch, capsys):
    (tmp_path / "report.json").write_text(
        json.dumps(_saved_report()), encoding="utf-8")
    import k6_port_lock

    def _no_radio(*args, **kwargs):
        raise RuntimeError("no radio in offline sandbox")

    monkeypatch.setattr(k6_port_lock, "serial_lock", _no_radio)
    assert bench.main(["--verify-only", "--prefix", str(tmp_path)]) == 0
    assert "SAVED-ONLY-PASS" in capsys.readouterr().out


def test_firmware_snapshots_idle_state_before_keyup():
    src = Path(__file__).resolve().parents[1] / "c" / "k6" / "mod" / "tx27_reg51_signed_probe.c"
    text = src.read_text(encoding="utf-8")
    assert text.index("old08 = api->fd_read(R_DCS_WORD)") < text.index("api->tx_on(LEASE_MS)")


def test_firmware_restores_registers_after_dekey_with_settle_poll():
    src = Path(__file__).resolve().parents[1] / "c" / "k6" / "mod" / "tx27_reg51_signed_probe.c"
    text = src.read_text(encoding="utf-8")
    assert text.index("api->tx_off()") < text.index("put_verify(api, R_DCS_WORD, old08)")
    assert text.count("fd_read(R_STATE)") >= 3
    assert "delay_us(1000u)" in text


def test_sdr_pyrtlsdr_open_failure_falls_through(tmp_path, monkeypatch):
    import sys
    import types
    fake = types.ModuleType("rtlsdr")

    class _NoDevice:
        def __init__(self, *args, **kwargs):
            raise OSError("no SDR in offline sandbox")

    fake.RtlSdr = _NoDevice
    monkeypatch.setitem(sys.modules, "rtlsdr", fake)
    cap = bench.SdrCapture(tmp_path, 433500000)
    assert cap._start_pyrtlsdr() is False


def test_sdr_binary_launch_failure_falls_through(tmp_path, monkeypatch):
    import shutil
    import subprocess
    monkeypatch.setattr(shutil, "which", lambda *args, **kwargs: "/usr/bin/rtl_sdr")

    def _no_launch(*args, **kwargs):
        raise OSError("no SDR in offline sandbox")

    monkeypatch.setattr(subprocess, "Popen", _no_launch)
    cap = bench.SdrCapture(tmp_path, 433500000)
    assert cap._start_binary() is False
