"""Offline tests for the Issue #30 six-frame BOUNDED_TX bench.

Only offline target: tests/test_k6_fdv1_six_frame_bench.py.
No hardware, no serial, no mocks of success.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from modem import pager
import k6_fdv1_six_frame_bench as bench


def test_fixed_bounds_constants():
    assert bench.FIXED_FREQUENCY_HZ == 433500000
    assert bench.MAX_TX_MS_HARD_LIMIT == 1900
    assert bench.N_FRAMES == 6
    assert len(bench.BEGIN_FRAME) == 6 and len(bench.END_FRAME) == 6
    assert bench.BEGIN_FRAME != bench.END_FRAME
    assert len(bench.DEFAULT_VOICE4) == 24


def test_build_is_begin_plus_4_voice_plus_end():
    frames = bench.build_six_frames()
    assert len(frames) == 36
    assert frames[:6] == bench.BEGIN_FRAME
    assert frames[-6:] == bench.END_FRAME
    assert frames[6:30] == bench.DEFAULT_VOICE4
    with pytest.raises(ValueError):
        bench.build_six_frames(b"\x00" * 23)


def test_pack_and_independent_score_pass():
    frames = bench.build_six_frames()
    packets, prof = bench.pack_experiment(frames)
    score = bench.score_packets(list(packets), prof)
    assert score["crc_ok"] and score["ordering_ok"] and score["pass"]
    assert score["frames"] == 6


def test_corrupted_crc_fails_scorer():
    frames = bench.build_six_frames()
    packets, prof = bench.pack_experiment(frames)
    bad = bytearray(packets[0])
    bad[20] ^= 0x01
    score = bench.score_packets([bytes(bad)], prof)
    assert not score["pass"]


def test_wrong_order_or_markers_fail():
    frames = bench.build_six_frames()
    # Keep BEGIN/END but scramble the 4 voice frames: must not score a pass.
    scrambled = frames[:6] + frames[18:24] + frames[12:18] + frames[6:12] + frames[24:30] + frames[30:]
    assert scrambled != frames
    packets, prof = bench.pack_experiment(scrambled)
    score = bench.score_packets(list(packets), prof)
    assert not score["pass"]
    # END/BEGIN swapped outright is refused at build time (fail-closed).
    with pytest.raises(ValueError):
        bench.pack_experiment(frames[-6:] + frames[6:30] + frames[:6])


def test_cli_bounds_reject_arbitrary_frequency_and_relaxed_watchdog():
    with pytest.raises(ValueError):
        bench.validate_bounds(1900, 440850000)
    with pytest.raises(ValueError):
        bench.validate_bounds(1901, 433500000)
    with pytest.raises(ValueError):
        bench.validate_bounds(0, 433500000)
    bench.validate_bounds(1900, 433500000)
    bench.validate_bounds(500, 433500000)


def test_harness_inert_by_default_and_fail_closed_on_allow_tx(capsys, tmp_path):
    rc = bench.main(["--output", str(tmp_path / "r.json")])
    assert rc == 0
    out = capsys.readouterr().out
    assert '"tx_attempted": false' in out
    rc = bench.main(["--allow-tx", "--output", str(tmp_path / "r2.json")])
    assert rc == 0
    out = capsys.readouterr().out
    assert "PHYSICAL BLOCKED" in out
    rc = bench.main(["--max-tx-ms", "5000"])
    assert rc == 2
    rc = bench.main(["--frequency-hz", "446000000"])
    assert rc == 2



def test_scorer_uses_known_reference_not_reconstructed_audio_frames():
    import hashlib
    original=bench.build_six_frames()
    rotated=original[:6]+original[12:30]+original[6:12]+original[30:]
    assert rotated!=original
    packets,prof=bench.pack_experiment(rotated)
    result=bench.score_packets(list(packets),prof)
    assert result["crc_ok"] and result["frames"]==6
    assert result["ordering_ok"] is False and result["pass"] is False
    # A custom predetermined voice vector can still be accepted if it is
    # the prior known reference; it must never be inferred from receiver.
    result2=bench.score_packets(list(packets),prof,expected_frames=rotated)
    assert result2["pass"] is True


def test_scorer_handles_one_shot_packet_iterators_without_consuming_them():
    frames=bench.build_six_frames()
    packets,prof=bench.pack_experiment(frames)
    result=bench.score_packets(iter(packets),prof)
    assert result["pass"] is True
    assert result["packets_seen"]==len(packets)


def test_mandatory_supervisor_flags_exist():
    p = bench.build_parser()
    names = {a.dest for a in p._actions}
    for flag in ("preflight_only", "run", "verify_only", "prefix",
                 "dummy_load_confirmed", "operator_lease_confirmed",
                 "queue_lease_acknowledged", "max_tx_ms", "frequency_hz"):
        assert flag in names, flag


def test_modes_are_mutually_exclusive():
    assert bench.main(["--preflight-only", "--run", "--prefix", "x"]) == 2
    assert bench.main(["--run", "--verify-only", "--prefix", "x"]) == 2


def test_run_refuses_without_prefix_and_leases(capsys):
    rc = bench.main(["--run"])
    assert rc == 2
    rc = bench.main(["--run", "--prefix", "x",
                     "--dummy-load-confirmed",
                     "--operator-lease-confirmed",
                     "--queue-lease-acknowledged",
                     "--frequency-hz", "446000000"])
    assert rc == 2
    rc = bench.main(["--run", "--prefix", "x",
                     "--dummy-load-confirmed",
                     "--operator-lease-confirmed"])
    assert rc == 2


def test_verify_only_requires_prefix_and_never_passes_without_radio(tmp_path):
    assert bench.main(["--verify-only"]) == 2
    missing = tmp_path / "no-such-run"
    rc = bench.main(["--verify-only", "--prefix", str(missing)])
    assert rc == 2


def test_preflight_only_is_offline_no_hardware(tmp_path):
    rc = bench.main(["--preflight-only", "--output", str(tmp_path / "p.json")])
    assert rc in (0, 2)
    # Preflight must never claim a hardware run: no imports of serial/RF.
    src = (bench.ROOT / "tools" / "k6_fdv1_six_frame_bench.py").read_text()
    top = "\n".join(src.splitlines()[:40])
    assert "k6_live" not in top and "serial" not in top


def test_probe_source_fifo_before_pa_and_no_r40_after():
    src = bench.PROBE_SOURCE.read_text()
    pa_at = src.find("PA ACTIVE")
    fill_at = src.find("FIFO initial fill")
    txon_at = src.find("tx_on(")
    assert -1 not in (pa_at, fill_at, txon_at) and fill_at < pa_at <= txon_at
    assert "0x40" not in src[pa_at:]
    assert "fd_write(0x40" not in src
    assert "#define K6_MODULE_LEVEL 3" in src
    assert "#define FDV1_HZ 433500000" in src
    assert "#define FDV1_MAX_MS 1900" in src


def test_sdr_evidence_path_never_passes_without_capture():
    frames = bench.build_six_frames()
    _, prof = bench.pack_experiment(frames)
    assert bench.score_sdr_evidence(None, prof)["pass"] is False
    assert bench.score_sdr_evidence([], prof)["pass"] is False
    packets, _ = bench.pack_experiment(frames)
    good = bench.score_sdr_evidence(list(packets), prof, expected_frames=frames)
    assert good["pass"] is True and good["evidence"] == "independent-sdr"
    bad = bench.score_sdr_evidence([bytes(b) for b in packets][::-1]
                                   if len(packets) > 1 else [b"\x00" * 64],
                                   prof, expected_frames=frames)
    assert bad["pass"] is False


def test_truncated_or_padded_payload_fails():
    frames = bench.build_six_frames()
    with pytest.raises(ValueError):
        bench.pack_experiment(frames[:-6])
    with pytest.raises(ValueError):
        bench.pack_experiment(frames + frames[:6])


def test_native_fsk_module_compiles_with_required_entry():
    from modem import k6mod
    source=bench.ROOT/"c/k6/mod/fdv1_six_frame_probe.c"
    code,entry=k6mod.build(str(source))
    assert len(code)>0
    assert entry==k6mod.bin_entry(code)


def test_fdv1_session_requires_real_begin_voice_end_rf_packets():
    # Independent wire review: 6 codec frames packed together = one L64
    # packet, but full FDV1 session has 0xE2 BEGIN and END controls.
    assert hasattr(bench,"build_fdv1_rf_session_packets"), "no FDV1 control packets"
    packets=bench.build_fdv1_rf_session_packets()
    assert len(packets)==3, "need BEGIN control + L64 voice + END control"
    assert packets[0][0]==0xE2 and packets[-1][0]==0xE2
    assert packets[1][0]==0xA9
    assert len(set(packets))==3


def test_adjacent_voice_swap_fails():
    frames = bench.build_six_frames()
    # Swap two adjacent voice frames only: must still fail.
    swapped = frames[:6] + frames[12:18] + frames[6:12] + frames[18:30] + frames[30:]
    assert swapped != frames
    packets, prof = bench.pack_experiment(swapped)
    score = bench.score_packets(list(packets), prof)
    assert score["crc_ok"] and score["frames"] == 6
    assert score["ordering_ok"] is False and score["pass"] is False


def test_rf_session_is_three_guarded_33_word_packets():
    plains = bench.build_fdv1_rf_session_packets()
    assert [p[0] for p in plains] == [0xE2, 0xA9, 0xE2]
    words = bench.rf_words_for_session(plains)
    assert len(words) == 3 and all(len(w) == 33 for w in words)
    assert all(w[-1] == bench.GUARD_WORD for w in words)
    assert sum(len(w) for w in words) == bench.EXPECTED_MODULE_RESULT == 99


def test_probe_vector_agrees_with_bench():
    src = bench.PROBE_SOURCE.read_text()
    assert "static const uint8_t FDV1_VOICE[24]" in src
    assert f"0x{bench.FDV1_SESSION_TAG:016X}" in src.upper().replace("0X", "0x") or \
        f"{bench.FDV1_SESSION_TAG:#x}" in src
    assert "0xA55A" in src and "fsk_configured" not in src
    assert "return sent == 99 ? 99 : 0" in src


def test_no_trusted_rf_pass_from_prebuilt_fixture_payloads():
    import inspect
    src=inspect.getsource(bench.run_bounded_experiment)
    assert "find_frames(" in src or "decode_iq(" in src
    assert "select_guarded(" in src
    assert "run_module(" in src
    assert "mutate_library(" in src
