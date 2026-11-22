"""Fully offline PA11 replay: real-radio regressions can use private NPZs."""
from pathlib import Path
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from k6_pa11_replay import load_recording, main, replay, source_matches
from modem import aprs


def known_packet():
    frame = aprs.frame("N0CALL-1", "APRS", ">Offline PA11 replay check")
    afsk, _ = aprs.packet_audio([frame], fs=8000, pre_flags=24)
    samples = np.rint(np.clip(170 + 55 * afsk, 0, 253)).astype(np.uint8)
    samples = np.pad(samples, (200, 8192 - len(samples) - 200), constant_values=170)
    return samples, frame


def raw_report(samples):
    lines = ["pa11wait armed floor=91 rise_db=10",
             "pa11wait hit rssi=120 sq=0201",
             "pa11pcm n=8192 w=180 h=3 drop=128 q=7",
             "pa11pcm r47=6140 r48=82df",
             "pa11pcm tick100us=10240 lo=%d hi=%d" % (samples.min(), samples.max())]
    for i in range(0, len(samples), 24):
        lines.append("d8 %04x%s" % (i, bytes(samples[i:i+24]).hex()))
    lines += ["pa11pcm end n=8192"]
    return {"ram": True, "returned": True, "result": 8192, "reports": lines}


def test_lossless_npz_and_ram_json_replay_agree(tmp_path):
    import json
    samples, frame = known_packet()
    npz = tmp_path / "radio.npz"
    raw = tmp_path / "radio.json"
    np.savez_compressed(npz, samples=samples.astype(np.uint16),
                        measured_sample_rate_hz=8000.)
    raw.write_text(json.dumps(raw_report(samples)))
    a, b = replay(npz), replay(raw)
    for got in (a, b):
        assert got["receive_only"] is True
        assert got["samples"] == 8192
        assert got["crc_valid_ax25_frames"] == 1
        assert got["frames"][0]["hex"] == frame.hex()
        assert source_matches(got, "N0CALL-1")
        assert not source_matches(got, "N0CALL")
        assert not source_matches(got, "APRS")
    assert a["frames"] == b["frames"]
    from scipy import signal
    from k6_d74_iq_decode import find_flag_and_frames
    # Production tone_profile detrends the PA11 DC offset before the sweep.
    sweep = find_flag_and_frames(signal.detrend(samples.astype(float)), 8000)
    matching = [f for f in sweep["frames"] if f["hex"] == frame.hex()]
    assert matching
    assert all(0 <= f["start_s"] < f["end_s"] <= 1.024 for f in matching)


def test_non_ax25_audio_never_masquerades_as_packet(tmp_path):
    p = tmp_path / "white-noise.npz"
    random = np.random.default_rng(410).integers(70, 230, 8192, dtype=np.uint8)
    np.savez_compressed(p, samples=random, measured_sample_rate_hz=8904.35)
    report = replay(p)
    assert report["crc_valid_ax25_frames"] == 0
    assert report["frames"] == []
    assert not source_matches(report, "N0CALL-1")


def test_rejects_bad_metadata_and_incomplete_ram_reports(tmp_path):
    p = tmp_path / "missing.npz"
    np.savez(p, samples=np.zeros(8192, np.uint8))
    with pytest.raises(ValueError, match="must contain"):
        load_recording(p)
    p = tmp_path / "invalid.npz"
    np.savez(p, samples=np.zeros((64, 128), np.uint8),
             measured_sample_rate_hz=8000.)
    with pytest.raises(ValueError, match="unsigned integer"):
        load_recording(p)
    import json
    p = tmp_path / "short.json"
    samples, _ = known_packet()
    damaged = raw_report(samples)
    damaged["reports"].pop(-2)
    p.write_text(json.dumps(damaged))
    with pytest.raises(ValueError, match="incomplete sample stream"):
        replay(p)


def test_cli_expected_source_and_no_overwrite(tmp_path):
    samples, _ = known_packet()
    p = tmp_path / "capture.npz"
    out = tmp_path / "verified.json"
    np.savez(p, samples=samples, measured_sample_rate_hz=8000.)
    assert main([str(p), "--report", str(out), "--expect-source", "N0CALL-1"]) == 0
    assert out.exists()
    with pytest.raises(SystemExit):
        main([str(p), "--report", str(out)])
    assert main([str(p), "--expect-source", "AG7SU-7"]) == 2
