"""Offline tests for the BOUNDED_TX two-burst harness. No hardware, no RF, no serial."""
import inspect
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import k6_tx24b_bench as bench

PROBE = ROOT / "c/k6/mod/tx24b_fsk_reg40_probe.c"


def test_cli_defaults_are_bounded():
    args = bench.build_parser().parse_args([])
    assert args.frequency_hz == 433500000
    assert args.max_tx_ms <= 1900


def test_arbitrary_frequency_refused():
    with pytest.raises(ValueError):
        bench.validate_config(433700000, 1900, 0x3516, 0x3540)
    with pytest.raises(ValueError):
        bench.build_plan(144390000, 1900, 0x3516, 0x3540)


def test_watchdog_over_1900_refused_and_never_relaxed():
    for bad in (1901, 5000, 0, -1):
        with pytest.raises(ValueError):
            bench.validate_config(433500000, bad, 0x3516, 0x3540)
    src = PROBE.read_text()
    assert "#define TX24B_MAX_TX_MS 1900u" in src
    assert "tx_on(TX24B_MAX_TX_MS)" in src


def test_two_bursts_reg40_fixed_per_burst():
    plan = bench.build_plan(433500000, 1900, 0x3516, 0x3540)
    assert len(plan) == 2
    assert plan[0].reg40 == 0x3516 and plan[1].reg40 == 0x3540
    assert all(b.baud == 4800 and b.frequency_hz == 433500000 for b in plan)


def test_no_midframe_register_write_in_firmware():
    # Safety property (kept, not weakened): REG40 is set once before the
    # FIFO fill and never again after the fill starts, after the 08F8
    # frame-start, or inside the status-poll loop. The FIFO initial fill
    # itself (R_FIFO putw) and the single frame-start CTRL write are
    # required and explicitly allowed; only REG40/DEVIATION writes and
    # poll-loop writes are forbidden.
    src = PROBE.read_text()
    send_one = src.split("static int send_one")[1].split("#endif")[0]
    assert "R_DEVIATION" in send_one  # set once before the FIFO fill
    pre_fill, fifo = send_one.split("for(i=0;i<TX24B_WORDS;i++)")
    assert "R_DEVIATION" in pre_fill
    assert "DEVIATION" not in fifo  # no REG40 write after fill starts
    assert "R_GAIN" not in fifo and "R_BAUD" not in fifo
    fill_setup, poll = fifo.split("for(;;)")
    assert "R_FIFO" in fill_setup  # required initial fill still present
    assert "putw" not in poll  # poll loop performs no register writes
    assert (send_one.index("R_DEVIATION") < send_one.index("TX24B_WORDS;i++")
            < send_one.index("0x08f8u") < send_one.index("for(;;)"))
    # Per-burst PA gating: REG40 + FIFO fill happen with PA off; PA is keyed
    # only after the fill and dekeyed before the next burst, so no REG40
    # write ever occurs after PA activation.
    assert "tx_pa(1)" in send_one
    assert (send_one.index("R_DEVIATION") < send_one.index("TX24B_WORDS;i++")
            < send_one.index("tx_pa(1)") < send_one.index("0x08f8u"))
    assert "DEVIATION" not in send_one.split("tx_pa(1)")[1]
    assert "tx_pa(0)" in send_one  # every keyed burst dekeys before returning
    k6_pre_loop = src.split("int k6_main")[1].split("for(frame=0")[0]
    assert "tx_pa(1)" not in k6_pre_loop  # no hold-across-bursts PA


def test_firmware_restores_exact_snapshot_and_dekeys():
    src = PROBE.read_text()
    assert "old[TX24B_SNAPSHOT_REGS]" in src
    assert "a->tx_off()" in src
    assert "tx_pa(0)" in src
    assert "ret=-16" in src  # restore mismatch fails, never silently passes


def test_module_inert_by_default():
    src = PROBE.read_text()
    assert "#define TX24B_BENCH_ENABLE 0" in src
    assert "tx24b inert" in src


def test_physical_path_fail_closed_without_both_gates(tmp_path):
    args = bench.build_parser().parse_args([])
    args.offline = False
    args.dummy_load_confirmed = True
    args.operator_lease_confirmed = False
    with pytest.raises(ValueError, match="dummy-load-confirmed"):
        bench.run_transaction(args)


def test_no_retransmit_single_scoring_pass():
    good = [{"sync_corr": 0.99, "marker_errors": 0},
            {"sync_corr": 0.98, "marker_errors": 0}]
    assert bench.score_bursts(good)["qualified"] is True
    bad = [{"sync_corr": 0.99, "marker_errors": 0},
           {"sync_corr": 0.10, "marker_errors": 3}]
    report = bench.score_bursts(bad)
    assert report["qualified"] is False
    assert report["bursts"][0]["qualified"] is True  # independent per-burst verdicts
    assert report["bursts"][1]["qualified"] is False
    with pytest.raises(ValueError):
        bench.score_bursts(good[:1])  # wrong arity cannot pass


def test_offline_receipt_restored_and_untransmitted():
    plan = bench.build_plan(433500000, 1500, 0x3516, 0x3540)
    receipt = bench.run_offline(plan)
    assert receipt["original_state_restored"] is True
    assert receipt["transmissions"] == 0
    assert receipt["scoring"]["no_retry"] is True


def test_postflight_mismatch_fails():
    assert bench.verify_restoration({"a": 1}, {"a": 1}) is True
    assert bench.verify_restoration({"a": 1}, {"a": 2}) is False


def test_mandatory_one_shot_cli_flags_exist():
    parser = bench.build_parser()
    args = parser.parse_args([])
    for flag in ("preflight_only", "run", "verify_only", "prefix",
                 "dummy_load_confirmed", "operator_lease_confirmed",
                 "queue_lease_acknowledged", "max_tx_ms", "frequency_hz"):
        assert hasattr(args, flag), f"missing mandatory CLI flag {flag}"
    assert args.frequency_hz == 433500000 and args.max_tx_ms <= 1900
    assert args.prefix is None and args.port == "/dev/ttyUSB0"
    for flag in ("--preflight-only", "--run", "--verify-only", "--prefix",
                 "--dummy-load-confirmed", "--operator-lease-confirmed",
                 "--queue-lease-acknowledged", "--max-tx-ms", "--frequency-hz"):
        assert flag in parser.format_help()


def test_run_requires_prefix_and_all_three_gates(tmp_path):
    base = ["--run", "--prefix", str(tmp_path / "tx26")]
    with pytest.raises(ValueError, match="dummy-load-confirmed"):
        bench.run_transaction(bench.build_parser().parse_args(base))
    full = base + ["--dummy-load-confirmed", "--operator-lease-confirmed"]
    with pytest.raises(ValueError, match="queue-lease"):
        bench.run_transaction(bench.build_parser().parse_args(full))
    both = bench.build_parser().parse_args(
        ["--preflight-only", "--run", "--prefix", str(tmp_path / "x")])
    with pytest.raises(ValueError, match="exclusive"):
        bench.run_transaction(both)
    noprefix = bench.build_parser().parse_args(
        ["--run", "--dummy-load-confirmed", "--operator-lease-confirmed",
         "--queue-lease-acknowledged"])
    with pytest.raises(ValueError, match="--prefix"):
        bench.run_transaction(noprefix)


def test_run_path_never_reports_synthetic_success():
    src = inspect.getsource(bench.run_physical)
    assert "run_offline" not in src  # physical path never scores fixtures
    assert "0.99" not in src  # no canned sync value in the hardware path
    for token in ("module_capabilities", "RtlCapture", "summarize_raw_iq",
                  "cable_only", "no_retry"):
        assert token in src
    incomplete = bench.score_from_sdr_observation(
        capture_present=False, firmware_confirmed=False)
    assert incomplete["qualified"] is False
    assert incomplete["no_retry"] is True
    assert "incomplete" in incomplete["evidence"]
    unconfirmed = bench.score_from_sdr_observation(
        capture_present=True, firmware_confirmed=False,
        sync_corrs=[0.99, 0.99])
    assert unconfirmed["qualified"] is False
    observed = bench.score_from_sdr_observation(
        capture_present=True, firmware_confirmed=True,
        sync_corrs=[0.99, 0.98], marker_errors=[0, 0])
    assert observed["qualified"] is True
    assert all(b["provenance"] == "sdr-observed" for b in observed["bursts"])


def test_preflight_is_offline_and_reports_blockers_honestly():
    report = bench.preflight_check()
    assert report["no_radio_contact"] is True
    assert report["inert_by_default"] is True
    assert isinstance(report["probe_sha256"], str) and len(report["probe_sha256"]) == 64
    assert isinstance(report["compiled_ok"], bool)
    if not report["compiled_ok"]:
        assert "compiled_blocker" in report  # blocker named, never hidden
    top_imports = [line for line in Path(bench.__file__).read_text().splitlines()[:45]
                 if line.startswith("import ") or line.startswith("from ")]
    assert not any("k6_live" in line or "RtlCapture" in line or "serial_lock" in line
                   or "modem" in line for line in top_imports)


def test_verify_only_is_read_only():
    src = inspect.getsource(bench.verify_only)
    for token in ("library_read", "module_capabilities", "transmitting"):
        assert token in src
    for token in ("mutate_library", "run_module", "RtlCapture", "tune("):
        assert token not in src


def test_packed_slot_size_cap():
    assert bench.MAX_SLOT_BYTES == 16384
    assert "MAX_SLOT_BYTES" in inspect.getsource(bench.fingerprint_envelope)
    size = 16385
    body = b"\x00" * size
    img = (b"K6M\x01" + struct.pack("<HHIBBBB", size, 0, 1, 3, 1, 0, 30)
           + body + b"\x00" * 8)
    assert len(img) == size + 24
    with pytest.raises(ValueError, match="exceeds"):
        bench.fingerprint_envelope(img, 30)


def test_power_peak_without_a_public_sync_is_not_fsk_qualification(monkeypatch):
    """Broadband noise / continuous carrier can have a strong PSD peak."""
    import sys
    import types
    import numpy as np

    # Deliberately make the old PSD helper report strong signal with zero
    # clipping. This is not evidence of the required public sync.
    fake=types.ModuleType("k6_fsk_rf_record")
    fake.summarize_raw_iq=lambda *a,**kw:{
        "target_channel_peak_above_local_median_db":35.0,
        "adc_extreme_sample_fraction":0.0}
    monkeypatch.setitem(sys.modules,"k6_fsk_rf_record",fake)
    noise=np.zeros(8192,dtype=np.uint8)
    corr,errors=bench._sdr_burst_sync_estimates(
        noise,{"potential_occupied_or_overloaded":False})
    assert all(c < bench.MIN_SYNC_CORR or e > 0
               for c,e in zip(corr,errors)), "PSD alone is not sync correlation"


def test_current_original_vfos_are_accepted_not_hardcoded_stale_memory():
    live={"watching":0,"vfos":[
        {"hz":433500000,"mode":"FM","wide":True,"memory":False},
        {"hz":144390000,"mode":"FM","wide":True,"memory":False}
    ],"transmitting":False,"sleeping":False,"standby_idle":True}
    assert bench._baseline_vfos(live), "actual live 2026-11-24 baseline is A433.500/B144.390"


def test_empty_slot30_must_be_erased_after_temporary_install():
    import inspect
    src=inspect.getsource(bench.run_physical)
    # An empty baseline is not restored until temporary installed code is
    # actually erased. Merely marking original_module_restored=True is false.
    assert ("remove=True" in src or "erase_module(" in src or
            "remove_library_slot(" in src), "temporary slot30 image not removed"


def test_two_burst_experiment_does_not_pass_an_eight_burst_module_as_two():
    # Either target exactly two bursts with a new finite module, OR
    # report and score all eight frames without representing 8 as 2.
    assert (bench.EXPECTED_MODULE_RESULT == 66 or
            bench.BURST_COUNT == 8), "8x33-word probe cannot be reported as two 33-word bursts"


def test_sdr_sync_never_fabricates_from_psd_peak(monkeypatch):
    """Blocker pin: a strong PSD peak on modulated-looking IQ is not sync."""
    import sys
    import types
    import numpy as np

    fake = types.ModuleType("k6_fsk_rf_record")
    fake.summarize_raw_iq = lambda *a, **kw: {
        "target_channel_peak_above_local_median_db": 35.0,
        "adc_extreme_sample_fraction": 0.0}
    monkeypatch.setitem(sys.modules, "k6_fsk_rf_record", fake)
    rng = np.random.default_rng(26)
    lively = (rng.integers(0, 256, size=131072).astype(np.uint8) - 127).astype(np.uint8)
    assert len(np.unique(lively)) > 8  # not a flat capture, yet still no sync proof
    corr, errors = bench._sdr_burst_sync_estimates(
        lively, {"potential_occupied_or_overloaded": False})
    assert all(c < bench.MIN_SYNC_CORR or e > 0 for c, e in zip(corr, errors))


def test_module_entry_is_used_not_guessed_zero():
    """K6_MODULE_NAME may offset k6_main; the harness must use the real entry."""
    import inspect
    pre = inspect.getsource(bench.preflight_check)
    assert "entry == 0" not in pre and "entry != 0" not in pre
    assert "entry < len(code)" in pre
    run = inspect.getsource(bench.run_physical)
    assert "entry == 0" not in run and "entry != 0" not in run
    assert "entry < len(code)" in run
