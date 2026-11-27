"""Offline GP0 timing/compatibility gate for the optional 196B Sotto RAM reduction.

Exercises the actual generated ARMv6-M module, 10ms virtual GP0 PCM
queue, external SPI timing penalty, native FSK modem and independent
receiver. No radio, serial port, physical RF, bench lock or flash writes.
"""
from pathlib import Path
import numpy as np
import pytest
from sim.k6emu.rf.virtual_link import Channel
from tools.k6_sotto_virtual_link import accepted, prepare, trial

ROOT = Path(__file__).resolve().parents[1]

@pytest.fixture(scope="module")
def pair(tmp_path_factory):
    x = np.arange(3280)
    pcm = (9000 * np.sin(2 * np.pi * 320 * x / 8000)).astype("<i2")
    root = tmp_path_factory.mktemp("sotto-micro-pair")
    baseline_path, micro_path = root / "baseline", root / "micro"
    baseline_path.mkdir()
    micro_path.mkdir()
    baseline = prepare(ROOT, baseline_path, pcm=pcm, gp0=True)
    micro = prepare(ROOT, micro_path, pcm=pcm, gp0=True, ram_micro=True)
    assert baseline["reference"] == micro["reference"]
    return baseline, micro

def test_exact_module_build_and_read_only_pinned_source(pair):
    baseline, micro = pair
    assert len(baseline["code"]) == 9784
    assert len(micro["code"]) == 9764
    assert baseline["entry"] == micro["entry"]
    assert baseline["gp0"] and micro["gp0"]

@pytest.mark.parametrize("spi_byte_us,expect_pass", [(1.5,True),(2.0,False)])
def test_micro_preserves_pcm_and_rf_results_at_spi_limit(pair,spi_byte_us,expect_pass):
    baseline,micro = pair
    results = []
    for artifact in (baseline,micro):
        r = trial(artifact,Channel(),cpi=1.5,spi_us=34,
                  spi_byte_us=spi_byte_us,adc_cycles=2400,capture_codec=True)
        results.append(r)
        assert accepted(r) is expect_pass
        assert r["gp0_starts"] == 1
        assert not r["lease_expired"]
        assert not r["tx"]["active"]
    original,compact = results
    assert original["pcm_highwater"] == compact["pcm_highwater"]
    assert original["pcm_lost"] == compact["pcm_lost"]
    assert original["samples"] == compact["samples"]
    assert original["spi_reads"] == compact["spi_reads"]
    if expect_pass:
        assert original["session"]["complete"] and compact["session"]["complete"]
        assert original["codec_exact"] and compact["codec_exact"]
        assert original["received_codec_bytes"] == compact["received_codec_bytes"]
        assert len(original["received_codec_bytes"]) == 66
    else:
        assert original["pcm_lost"] and compact["pcm_lost"]
        assert original["module_return"] < 0 and compact["module_return"] < 0
        assert not original["session"]["complete"] and not compact["session"]["complete"]
