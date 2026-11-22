"""Host checks for receive-only PA11 PCM stream and strict report parsing."""
from __future__ import annotations

import importlib.util
import json
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "c/k6/mod/pa11pcm.c"
PARSER = ROOT / "tools/k6_pa11_pcm.py"
spec = importlib.util.spec_from_file_location("k6_pa11_pcm", PARSER)
pcm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pcm)


def capture(n=24):
    data = [5500 + (i % 7) * 5 for i in range(n)]
    rows = [
        "d %04x%s" % (i, "".join(f"{s:04x}" for s in data[i:i + 12]))
        for i in range(0, n, 12)
    ]
    return {
        "ram": True, "returned": True, "result": n,
        "reports": [
            f"pa11pcm n={n} w=90 h=3 drop=4096",
            "pa11pcm r47=6140 r48=82df",
            f"pa11pcm tick100us=14 lo={min(data)} hi={max(data)}",
            *rows, f"pa11pcm end n={n}",
        ],
    }, data


def test_module_builds_with_ram_envelope():
    from modem import k6mod
    code, entry = k6mod.build(str(MODULE))
    assert entry == 0 and k6mod.source_level(str(MODULE)) == 2
    assert len(code) + 24 <= 4096


def test_source_receive_only_does_not_write_rf_or_start_tx():
    source = MODULE.read_text(encoding="utf-8")
    for forbidden in ("api->fd_write(", "tx_on(", "tx_off(", "tx_pa(", "api->tune("):
        assert forbidden not in source
    assert "api->scratch(&room)" in source
    assert "wr(GPIOA_MODER,moder)" in source
    assert "wr(GPIOA_OSPEEDR,ospeed)" in source


def test_rssi_triggered_module_builds_and_is_receive_only():
    from modem import k6mod
    source = ROOT / "c/k6/mod/pa11pcm_rf.c"
    text = source.read_text(encoding="utf-8")
    assert "PA11_PCM_RF_TRIGGER 1" in text
    assert "PA11_PCM_DROP 3072u" in text
    code, entry = k6mod.build(str(source))
    assert entry == 0 and k6mod.source_level(str(source)) == 2
    assert len(code)+24 <= 4096
    sampler = MODULE.read_text(encoding="utf-8")
    assert "pa11wait armed" in sampler and "pa11wait hit" in sampler
    assert "PA11_RF_WAIT_MS 12000u" in sampler
    for forbidden in ("api->fd_write(", "api->tune(", "api->tx_on(",
                      "api->tx_pa(", "api->tx_off("):
        assert forbidden not in sampler
        assert forbidden not in text


def test_combined_rssi_and_monitor_module_builds_and_restores():
    from modem import k6mod
    combined = ROOT / "c/k6/mod/pa11pcm_rf_monitor.c"
    source = combined.read_text(encoding="utf-8")
    assert "#define PA11_PCM_MONITOR 1" in source
    assert "#define PA11_PCM_RF_TRIGGER 1" in source
    code, entry = k6mod.build(str(combined))
    assert entry == 0 and k6mod.source_level(str(combined)) == 2
    assert len(code)+24 <= 4096
    header = (ROOT/"c/k6/mod/pa11monitor.h").read_text(encoding="utf-8")
    for reg in ("0x47", "0x4D", "0x4E", "0x4F", "0x78"):
        assert header.count(f"api->fd_write({reg},") == 2
    assert "pa11mon_restore(api,&saved_monitor)" in MODULE.read_text()


def test_parser_keeps_post_capture_diagnostic():
    report, expected = capture()
    report["reports"].insert(-1, "pa11wait end rssi=101 sq=0201")
    report["reports"].insert(0, "pa11wait armed floor=90 rise_db=10")
    report["reports"].insert(1, "pa11wait hit rssi=110 sq=0201")
    samples, meta=pcm.parse_capture(report)
    assert samples.tolist()==expected
    assert len(meta["trigger_reports"])==3
    assert meta["trigger_reports"][-1].startswith("pa11wait end")


def test_parser_keeps_rssi_trigger_diagnostics():
    report, expected = capture()
    report["reports"][:0] = [
        "pa11wait armed floor=89 rise_db=10",
        "pa11wait hit rssi=116 sq=0002",
    ]
    samples, meta = pcm.parse_capture(report)
    assert samples.tolist() == expected
    assert meta["trigger_reports"] == report["reports"][:2]


def test_parse_good_stream_and_timing():
    report, expected = capture()
    samples, meta = pcm.parse_capture(report)
    assert samples.tolist() == expected
    assert meta["measured_sample_rate_hz"] == pytest.approx(24 * 10000 / 14)
    assert meta["af47"] == 0x6140
    assert meta["settling_samples"] == 4096


@pytest.mark.parametrize("mutate", [
    lambda r: r["reports"].pop(-2),
    lambda r: r["reports"].__setitem__(3, r["reports"][3].replace("d 0000", "d 000c")),
    lambda r: r["reports"].__setitem__(0, "invalid header"),
    lambda r: r["reports"].__setitem__(-1, "invalid footer"),
    lambda r: r.__setitem__("returned", False),
    lambda r: r.__setitem__("result", -2),
])
def test_rejects_corrupted_or_incomplete_capture(mutate):
    report, _ = capture()
    mutate(report)
    with pytest.raises(ValueError):
        pcm.parse_capture(report)


def test_out_of_range_values_refused():
    report, _ = capture()
    report["reports"][3] = "d 0000" + "ffff" + report["reports"][3][10:]
    with pytest.raises(ValueError):
        pcm.parse_capture(report)


def test_exports_npz_and_native_rate_wav(tmp_path):
    report, data = capture(120)
    capture_path = tmp_path / "capture.json"
    capture_path.write_text(json.dumps(report), encoding="utf-8")
    out = tmp_path / "rx"
    summary = pcm.export_capture(capture_path, out)
    assert summary["n"] == 120
    assert summary["peak_to_peak_counts"] == 30
    with np.load(out.with_suffix(".npz")) as npz:
        assert npz["samples"].tolist() == data
    with wave.open(str(out.with_suffix(".wav")), "rb") as wav:
        assert wav.getframerate() == round(summary["measured_sample_rate_hz"])
        assert wav.getnframes() == 120
        assert wav.getnchannels() == 1
    assert json.loads(out.with_suffix(".meta.json").read_text())["n"] == 120

def capture_q8(n=72):
    data=[160+(i%17) for i in range(n)]
    rows=["d8 %04x%s"%(i,"".join(f"{s:02x}" for s in data[i:i+24]))
          for i in range(0,n,24)]
    return dict(ram=True,returned=True,result=n,reports=[
        f"pa11pcm n={n} w=180 h=3 drop=128 q=7",
        "pa11pcm r47=6140 r48=82df",
        f"pa11pcm tick100us=90 lo={min(data)} hi={max(data)}",
        *rows,f"pa11pcm end n={n}"]),data


def test_full_packet_ram_module_is_rx_only_and_fits_envelope():
    from modem import k6mod
    path=ROOT/"c/k6/mod/pa11pcm_rf_monitor_full.c"
    source=path.read_text()
    assert "#define PA11_RF_WAIT_MS 60000u" in source
    assert "#define PA11_PCM_N 8192u" in source
    assert "#define PA11_PCM_W 180u" in source
    assert "#define PA11_PCM_8BIT 1" in source
    assert "PA11_PCM_RF_TRIGGER 1" in source
    assert "PA11_PCM_MONITOR 1" in source
    for forbidden in ("api->tune(", "api->tx_on(", "api->tx_off(", "api->tx_pa("):
        assert forbidden not in source
    code,entry=k6mod.build(str(path))
    assert entry==0 and k6mod.source_level(str(path))==2
    assert len(code)+24<=4096


def test_full_packet_8bit_pcm_parser_and_quantization(tmp_path):
    report,expected=capture_q8()
    values,meta=pcm.parse_capture(report)
    assert values.tolist()==expected
    assert meta["quant_shift_bits"]==7
    assert meta["n"]==72
    capture_path=tmp_path/"capture.json"
    capture_path.write_text(json.dumps(report))
    summary=pcm.export_capture(capture_path,tmp_path/"extended")
    assert summary["quant_shift_bits"]==7
    assert summary["n"]==72
    with np.load(tmp_path/"extended.npz") as z:
        assert z["samples"].tolist()==expected


def test_8bit_pcm_parser_rejects_missing_or_mixed_rows():
    report,_=capture_q8()
    report["reports"][3]=report["reports"][3].replace("d8 ","d ")
    with pytest.raises(ValueError):
        pcm.parse_capture(report)
    report,_=capture_q8()
    report["reports"].pop(-2)
    with pytest.raises(ValueError):
        pcm.parse_capture(report)
    report,_=capture_q8()
    report["reports"][0]=report["reports"][0].replace("q=7","q=6")
    with pytest.raises(ValueError):
        pcm.parse_capture(report)
