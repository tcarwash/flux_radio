"""Offline CLI replay, real recordings deliberately stay out of the repo."""
from __future__ import annotations

import json
from pathlib import Path
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
from k6_pa11_stream_replay import main, replay_chunks
from modem import aprs


def save_reference(tmp_path):
    frame = aprs.frame("N0CALL-3", "APRS", ">Stream CLI unit test")
    afsk, _ = aprs.packet_audio([frame], fs=8000, pre_flags=24)
    x = np.rint(np.clip(170+55*afsk, 0, 253)).astype(np.uint8)
    x = np.pad(x, (200, 8192-len(x)-200), constant_values=170)
    file = tmp_path/"radio.npz"
    np.savez_compressed(file, samples=x, measured_sample_rate_hz=8000.)
    return file, frame


def test_cli_replay_and_full_report(tmp_path, capsys):
    file, frame = save_reference(tmp_path)
    report_path = tmp_path/"stream-report.json"
    assert main([str(file), "--report", str(report_path),
                 "--expect-source", "N0CALL-3"]) == 0
    report = json.loads(report_path.read_text())
    assert report["hardware_continuous_capture_verified"] is False
    assert report["receive_only"] is True
    assert report["crc_valid_ax25_frames"] == 1
    assert bytes.fromhex(report["frames"][0]["hex"]) == frame
    assert report["dropped_samples"] == 0
    assert report["missing_samples"] == 0
    assert report["peak_decoder_samples"] <= 9216
    assert main([str(file), "--expect-source", "AG7SU-7"]) == 2
    with pytest.raises(SystemExit):
        main([str(file), "--report", str(report_path)])
    assert json.loads(report_path.read_text()) == report


def test_stalled_consumer_reports_loss_and_refuses_false_decode(tmp_path):
    file, _ = save_reference(tmp_path)
    report = replay_chunks(file, slots=2, drain_every=5)
    assert report["dropped_samples"] > 0
    assert report["missing_samples"] > 0
    assert report["resyncs"] > 0
    assert report["crc_valid_ax25_frames"] == 0
    # The latest drop may be at EOF and thus have no subsequent chunk
    # to expose a missing-sample boundary. Reported producer loss can
    # legitimately exceed the consumer's gap count.
    assert report["dropped_samples"] >= report["missing_samples"]
