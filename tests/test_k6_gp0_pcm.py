"""Offline-only GP0 DMA/PCM producer, DSP and report-contract tests."""
from __future__ import annotations

import ctypes
import json
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np
import pytest
from scipy import signal

from modem import aprs, bell202_clock

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/"c/k6/mod/gp0pcm_rx.c"
HEADER = ROOT/"c/k6/mod/gp0pcm_dsp.h"
sys.path.insert(0, str(ROOT/"tools"))
from k6_gp0_pcm import parse_capture, export_capture


def test_module_compiles_as_small_rx_only_ram_image():
    from modem import k6mod
    source = SOURCE.read_text()
    assert "#define K6_MODULE_LEVEL 2" in source
    for forbidden in ("api->tx_on(", "api->tx_off(", "api->tx_pa(",
                      "api->tune(", "api->fl_prog(", "api->fl_erase(",
                      "api->fd_write(0x33", "GPIOA_MODER"):
        assert forbidden not in source
    assert "restore(api,&sv,claimed,gp0);" in source
    assert "if(cleanup) ret=cleanup;" in source
    assert "MAX_STALL_CYCLES" in source
    assert "MAX_TOTAL_CYCLES" in source
    assert "TIM14_CNT" in source  # catches aliasing of the short TIM17 counter
    assert "PCM_LONG 6144u" in source
    assert "gp0pcm aborted" in source
    code, entry = k6mod.build(str(SOURCE))
    assert entry == 0 and k6mod.source_level(str(SOURCE)) == 2
    assert 0 < len(code)+24 <= 4096


@pytest.fixture(scope="module")
def native_dsp(tmp_path_factory):
    cc = shutil.which("gcc") or shutil.which("cc")
    if not cc:
        pytest.skip("native C compiler unavailable")
    folder = tmp_path_factory.mktemp("gp0pcm-host")
    code = folder/"gp0pcm_host.c"
    binary = folder/"gp0pcm_host.so"
    code.write_text("""
#include <stdint.h>
#include "c/k6/mod/gp0pcm_dsp.h"
int produce_pcm(const int16_t *input,uint32_t samples,uint32_t input_rate,
                uint8_t *output,uint32_t *crossings,uint32_t *bad) {
  gp0pcm_dsp_t dsp;uint32_t i,clock=0;int n=0;
  gp0pcm_init(&dsp,89000u);
  for(i=0;i<samples;i++) {
    uint32_t next=(uint32_t)((uint64_t)(i+1u)*96000000u/input_rate);
    if(gp0pcm_feed(&dsp,input[i],next-clock,&output[n])) n++;
    clock=next;
  }
  *crossings=dsp.crossings;*bad=dsp.bad_periods;
  return n;
}
""")
    subprocess.run([cc, "-O2", "-std=c99", "-fPIC", "-shared",
                    "-I", str(ROOT), str(code), "-o", str(binary)],
                   check=True, capture_output=True)
    lib = ctypes.CDLL(str(binary))
    lib.produce_pcm.argtypes = [
        ctypes.POINTER(ctypes.c_int16), ctypes.c_uint32, ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_uint8), ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ctypes.c_uint32)]
    lib.produce_pcm.restype = ctypes.c_int
    return lib


def modeled_gp0_pcm(lib, *, deviation=3000, input_rate=89000,
                    noise=0, frame=None):
    if frame is None:
        frame = aprs.frame("N0CALL-1", "APRS", ">GP0 PCM from synthetic digital IF")
    afsk, _ = aprs.packet_audio([frame], fs=8000, pre_flags=24)
    # 100-ms lead, so there is room for acquisition and a complete frame.
    afsk = np.pad(afsk, (800, 1000))
    audio = signal.resample_poly(afsk, input_rate//1000, 8)
    if noise:
        audio = audio + np.random.default_rng(102).normal(0, noise,
                                                          size=len(audio))
    freq = 16900 + deviation*audio
    phase = np.cumsum(2*np.pi*freq/input_rate)
    # These are the idealized ~89-kHz *post-DMA density* samples, not
    # the raw ~5.7-million-read/s PB1 DMA input.
    density = np.rint(48*np.sin(phase)).astype(np.int16)
    out = np.zeros(len(density), dtype=np.uint8)
    cross, bad = ctypes.c_uint32(), ctypes.c_uint32()
    n = lib.produce_pcm(
        density.ctypes.data_as(ctypes.POINTER(ctypes.c_int16)),
        len(density), input_rate,
        out.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)),
        ctypes.byref(cross), ctypes.byref(bad))
    return out[:n], frame, cross.value, bad.value


@pytest.mark.parametrize("deviation", [1500, 2500, 3500, 4300])
def test_dsp_recovers_crc_valid_ax25_from_modeled_fm_if(native_dsp, deviation):
    audio, frame, crossings, bad = modeled_gp0_pcm(
        native_dsp, deviation=deviation)
    report = bell202_clock.decode(audio.astype(float), 8000)
    assert 5000 < len(audio) < 8000
    assert crossings > len(audio)
    assert bad == 0
    assert any(entry["frame"] == frame for entry in report["frames"])


@pytest.mark.parametrize("input_rate", [85000, 89000, 91000])
def test_dsp_tolerates_input_dma_rate_variation(native_dsp, input_rate):
    audio, frame, _, _ = modeled_gp0_pcm(native_dsp, input_rate=input_rate)
    assert any(hit["frame"] == frame
               for hit in bell202_clock.decode(audio.astype(float), 8000)["frames"])


def mock_report(samples, *, n=None):
    n = len(samples) if n is None else n
    return dict(ram=True, returned=True, result=n, reports=[
        "gp0wait armed floor=91", "gp0wait hit",
        f"gp0pcm n={n} fs=8000 lost=0",
        f"gp0pcm stats raw={n*713} cyc={n*12000+600} wait={n*3000}",
        f"gp0pcm ifcross={n*2} bad=0",
        *(f"d8 {i:04x}{bytes(samples[i:i+24]).hex()}"
          for i in range(0,len(samples),24)),
        f"gp0pcm end n={n}",
    ])


def test_modeled_gp0_pcm_to_exported_raw_replay(native_dsp, tmp_path):
    from k6_pa11_replay import replay
    audio, expected, _, _ = modeled_gp0_pcm(native_dsp, deviation=3500)
    # Extend the synthetic quiet tail to the long module's exact
    # 6,144-sample reporting contract without altering its packet.
    audio = np.pad(audio, (0, max(0, 6144-len(audio))), constant_values=128)
    original = tmp_path/"native-gp0.json"
    original.write_text(json.dumps(mock_report(audio[:6144])))
    prefix = tmp_path/"native-gp0"
    export_capture(original, prefix)
    result = replay(prefix.with_suffix(".npz"))
    assert result["crc_valid_ax25_frames"] == 1
    assert result["frames"][0]["hex"] == expected.hex()


def test_strict_gp0_capture_report_and_lossless_export(tmp_path):
    counts = np.arange(6144, dtype=np.uint16).astype(np.uint8)
    report = mock_report(counts)
    captured, meta = parse_capture(report)
    assert np.array_equal(captured, counts)
    assert meta["nominal_rate_hz"] == 8000
    assert meta["gap_samples"] == 0
    raw = tmp_path/"capture.json"
    raw.write_text(json.dumps(report))
    prefix = tmp_path/"gp0"
    exported = export_capture(raw, prefix)
    assert exported["samples"] == 6144
    with np.load(tmp_path/"gp0.npz") as d:
        assert np.array_equal(d["samples"], counts)
        assert float(d["measured_sample_rate_hz"]) == 8000.
    assert (tmp_path/"gp0.wav").exists()
    with pytest.raises(ValueError, match="overwrite"):
        export_capture(raw, prefix)


@pytest.mark.parametrize("edit", [
    lambda r: r["reports"].pop(-2),
    lambda r: r["reports"].__setitem__(5, "d8 0001aa"),
    lambda r: r["reports"].__setitem__(2, "gp0pcm n=4096 fs=8000 lost=64"),
    lambda r: r["reports"].__setitem__(3, "gp0pcm stats raw=5 cyc=7 wait=1"),
    lambda r: r["reports"].__setitem__(4, "gp0pcm ifcross=0 bad=0"),
    lambda r: r["reports"].__setitem__(1, "gp0wait fake"),
    lambda r: r.__setitem__("result", -10),
    lambda r: r.__setitem__("returned", False),
])
def test_rejects_gaps_bad_reports_and_abort(edit):
    report = mock_report(np.full(4096, 128, dtype=np.uint8))
    edit(report)
    with pytest.raises(ValueError):
        parse_capture(report)


def test_hardware_cli_refuses_without_explicit_opt_in(tmp_path):
    from k6_gp0_pcm_capture import main
    destination = tmp_path/"would-be-radio"
    with pytest.raises(SystemExit):
        main(["--out-dir", str(destination)])
    assert not destination.exists()
