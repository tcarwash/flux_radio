"""Offline device-free tests for K6 experiment 40 (TX-27B RX-only baseline).

Only this file may run in the supervisor sandbox. No serial, USB, RF, or
hardware is touched: scoring and gates are pure functions of the module
source text and of say-line fixtures written to tmp_path.
SPDX-License-Identifier: MIT"""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, ROOT)

import k6_exp_40_bench as bench

SRC = os.path.join(ROOT, "c", "k6", "mod", "k6_exp_40_probe.c")

A_NONZERO = ["EXP40 A 51=1A2B 08=00C1 52=0000",
             "EXP40 A 70=0000 71=0000 30=0003"]
B_NONZERO = ["EXP40 B 51=1A2B 08=00C1 52=0000",
             "EXP40 B 70=0000 71=0000 30=0003"]
A_ZERO = ["EXP40 A 51=0000 08=00C1 52=0000",
          "EXP40 A 70=0000 71=0000 30=0003"]
B_ZERO = ["EXP40 B 51=0000 08=00C1 52=0000",
          "EXP40 B 70=0000 71=0000 30=0003"]


def test_source_gate_passes_on_shipped_module():
    assert bench.check_source(SRC) == []


def test_source_gate_refuses_tx_symbols(tmp_path):
    bad = tmp_path / "bad.c"
    bad.write_text("#define K6_MODULE_LEVEL 2\n"
                   "int k6_main(const void *a){ a->tx_on(100); a->fd_write(1,2); return 0; }\n"
                   "/* fd_read K6_MODULE_LEVEL 2 EXP40 */\n")
    violations = bench.check_source(bad)
    assert any("tx_on" in v for v in violations)
    assert any("fd_write" in v for v in violations)


def test_source_gate_refuses_raised_level(tmp_path):
    bad = tmp_path / "lvl.c"
    bad.write_text("#define K6_MODULE_LEVEL 3\n/* fd_read EXP40 */\n")
    assert any("ceiling" in v for v in bench.check_source(bad))


def test_bounds_ceiling():
    with pytest.raises(ValueError):
        bench.validate_bounds(1901, bench.FIXED_FREQUENCY_HZ)
    with pytest.raises(ValueError):
        bench.validate_bounds(500, 440000000)
    assert bench.validate_bounds(1900, 433500000) == (1900, 433500000)
    assert bench.validate_bounds(1, 433500000) == (1, 433500000)


def test_cli_rejects_arbitrary_frequency_and_long_tx(capsys):
    assert bench.main(["--max-tx-ms", "1901"]) == 2
    assert bench.main(["--frequency-hz", "440000000"]) == 2


def test_stable_nonzero_is_normal_observation():
    a, b = bench.parse_say_lines(A_NONZERO + B_NONZERO)
    v = bench.classify(a, b, 22, chip_id=0x4829)
    assert v["outcome"] == "BASELINE_OK_NONZERO"
    assert v["reg51"] == "1A2B"


def test_stable_zero_is_completed_baseline():
    a, b = bench.parse_say_lines(A_ZERO + B_ZERO)
    v = bench.classify(a, b, 22, chip_id=0x4829)
    assert v["outcome"] == "BASELINE_OK_ZERO"


def test_mismatch_is_inconclusive_not_negative():
    a, b = bench.parse_say_lines(A_NONZERO + B_ZERO)
    assert bench.classify(a, b, 22)["outcome"] == "INVALID"
    assert bench.classify(a, b, -13)["outcome"] == "INCONCLUSIVE_MISMATCH"


def test_outcome_ladder_distinguishes_refusal_and_loader():
    a, b = bench.parse_say_lines(A_NONZERO + B_NONZERO)
    assert bench.classify(a, b, -2)["outcome"] == "REFUSED"
    assert bench.classify(a, b, -15)["outcome"] == "LOADER_FAILURE"
    assert bench.classify(a, b, 0)["outcome"] == "RF_RESULT_UNEXPECTED"
    assert bench.classify(a, b, 22, chip_id=0x1234)["outcome"] == "BLOCKED"


def test_malformed_report_is_invalid(tmp_path):
    f = tmp_path / "say.txt"
    f.write_text("EXP40 A 51=1A2B\nEXP40 B 51=ZZZZ\n")
    assert bench.score_offline(f, 22)["outcome"] == "INVALID"


def test_offline_scoring_deterministic_and_measurable(tmp_path, capsys):
    f = tmp_path / "say.txt"
    f.write_text("\n".join(A_NONZERO + B_NONZERO) + "\n")
    out = tmp_path / "verdict.json"
    rc = bench.main(["--say-lines", str(f), "--return-code", "22",
                     "--manifest-out", str(out)])
    assert rc == 0
    first = json.loads(out.read_text())
    rc2 = bench.main(["--say-lines", str(f), "--return-code", "22",
                      "--manifest-out", str(out)])
    assert rc2 == 0
    assert json.loads(out.read_text()) == first
    assert first["registers"]["51"] == "1A2B"
    assert "expected_observation" in first
    assert first["bounds"]["tx_performed"] is False


def test_hardware_path_blocked_without_session():
    assert bench.main(["--port", "/dev/ttyUSB0"]) == 2


def test_split_lines_merge_across_both_lines_per_bank():
    a, b = bench.parse_say_lines(A_NONZERO + B_NONZERO)
    assert set(a) == set(bench.REGS) == set(b)
    assert a["70"] == "0000" and b["30"] == "0003"


def test_duplicate_register_word_is_malformed():
    dup = ["EXP40 A 51=1A2B 08=00C1 52=0000",
           "EXP40 A 70=0000 71=0000 30=0003",
           "EXP40 A 51=1A2B 08=00C1 52=0000"]
    with pytest.raises(ValueError):
        bench.parse_say_lines(dup + B_NONZERO)


def test_gate_ignores_forbidden_names_in_comments_but_not_code(tmp_path):
    doc_only = tmp_path / "doc.c"
    doc_only.write_text("/* never calls fd_write, tx_on, tx_pa in this module */\n"
                        "#define K6_MODULE_LEVEL 2\n"
                        "/* fd_read EXP40 */\n")
    assert bench.check_source(doc_only) == []
    code = tmp_path / "code.c"
    code.write_text("/* doc */\n#define K6_MODULE_LEVEL 2\n/* fd_read EXP40 */\n"
                    "int k6_main(const void *a){ return a->fd_write(1,2); }\n")
    assert any("fd_write" in v for v in bench.check_source(code))


def test_mandatory_cli_flags_exist():
    p = bench.build_parser()
    for flag in ("--preflight-only", "--run", "--verify-only", "--prefix",
                 "--dummy-load-confirmed", "--operator-lease-confirmed",
                 "--queue-lease-acknowledged", "--max-tx-ms", "--frequency-hz"):
        assert any(a.option_strings and flag in a.option_strings for a in p._actions), flag


def test_run_without_leases_is_blocked(tmp_path):
    rc = bench.main(["--run", "--prefix", str(tmp_path / "exp40")])
    assert rc == 2
    assert list(tmp_path.glob("*.exp40.json")) == []


def test_preflight_only_touches_no_radio(tmp_path, capsys):
    out = tmp_path / "preflight.json"
    rc = bench.main(["--preflight-only", "--manifest-out", str(out)])
    assert rc in (0, 2)
    assert out.exists()
    manifest = json.loads(out.read_text())
    assert manifest["mode"] == "preflight-only"
    assert manifest["bounds"]["tx_performed"] is False


def test_no_serial_import_at_module_top():
    text = open(os.path.join(ROOT, "tools", "k6_exp_40_bench.py")).read()
    head = text.split('"""', 3)[2] if text.count('"""') >= 2 else text
    assert "import serial" not in head.split("def ")[0]


def test_sdr_scoring_path_is_independent_and_never_rf_pass():
    np = pytest.importorskip("numpy")
    samples = (np.arange(4096, dtype=float) - 2048) / 4096
    v = bench.score_sdr_samples(list(samples))
    assert v["outcome"] == "AMBIENT_ONLY"
    assert v["rf_pass_claimed"] is False
    assert v["samples"] == 4096
    assert "rms" in v and "peak_dbfs" in v


def test_sdr_short_capture_is_invalid_not_pass():
    v = bench.score_sdr_samples([1j] * 10)
    assert v["outcome"] == "INVALID"


def test_sdr_file_scoring_offline(tmp_path):
    np = pytest.importorskip("numpy")
    f = tmp_path / "witness.npz"
    rng = np.random.default_rng(40)
    np.savez_compressed(f, samples=(rng.standard_normal(4096)
                                   + 1j * rng.standard_normal(4096)))
    v = bench.score_sdr_file(f)
    assert v["outcome"] == "AMBIENT_ONLY"
    assert v["rf_pass_claimed"] is False
    say = tmp_path / "say.txt"
    say.write_text("\n".join(A_NONZERO + B_NONZERO) + "\n")
    full = bench.score_offline(say, 22, sdr_iq=f)
    assert full["outcome"] == "BASELINE_OK_NONZERO"
    assert full["sdr_witness"]["outcome"] == "AMBIENT_ONLY"
    assert full["sdr_witness"]["rf_pass_claimed"] is False


def test_sdr_missing_file_fails_closed(tmp_path):
    v = bench.score_sdr_file(tmp_path / "absent.npz")
    assert v["outcome"] in ("BLOCKED", "INVALID")
    assert v["rf_pass_claimed"] is False


def test_sdr_capture_without_device_fails_closed(tmp_path):
    try:
        bench.capture_sdr_ambient(str(tmp_path / "amb"), bench.FIXED_FREQUENCY_HZ,
                                  seconds=0.01)
    except (RuntimeError, ValueError, OSError) as exc:
        assert "closed" in str(exc) or "unavailable" in str(exc)
    else:
        out = tmp_path / "amb.sdr.npz"
        assert out.exists()
