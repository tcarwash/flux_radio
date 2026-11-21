"""Explicit laboratory RAM execution for API26, never default or RF OTA."""
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_k6_capability_sim import simulated_radio
import k6_live
from k6_live import LiveLink
from modem import k6mod

ROOT=Path(__file__).resolve().parents[1]
IMAGE=os.environ.get("K6_SIM_LIVE_IMAGE")


def test_default_host_rejects_high_api_without_upload():
    class Host:
        def module_capabilities(self):
            raise AssertionError("Should refuse before probing firmware")
    code,entry=k6mod.build(str(ROOT/"c/k6/mod/txmicstate.c"))
    envelope=k6mod.image(code,entry,123,None,level=26)
    with pytest.raises(ValueError,match="API 1-2"):
        LiveLink.run_ram(Host(),envelope)


def test_source_has_build_gate_and_preserves_default():
    src=(ROOT/"c/k6/k6_mod.c").read_text()
    host=(ROOT/"tools/k6_live.py").read_text()
    builder=(ROOT/"firmware/k6-aura/build-fd6818b.sh").read_text()
    cbuild=(ROOT/"tools/k6_build.sh").read_text()
    assert "#if defined(K6_LAB_RAM_API26)" in src
    assert "a[12] > 26" in src and "a[12] > 2" in src
    assert "allow_higher_api=False" in host
    assert "--confirm-attended-bench" in host
    assert "K6_LAB_RAM_API26" in builder and "K6_MICIN_TX" in builder
    assert "-DK6_LAB_RAM_API26" in cbuild


def test_compiled_lab_high_api_inert_module(simulated_radio,monkeypatch):
    if not IMAGE or os.environ.get("K6_SIM_LAB_RAM_API26")!="1":
        pytest.skip("requires explicit API26 RAM compiled test image")
    port=simulated_radio(Path(IMAGE).read_bytes(),cable_only=True)
    monkeypatch.setattr(k6_live,"time",
                        SimpleNamespace(monotonic=port.monotonic,sleep=port.sleep))
    link=LiveLink(port,timeout=3,initial_seq=0)
    caps=link.module_capabilities()
    assert caps["module_api_max"]==26 and caps["cable_only"]
    before=bytes(port.board.flash_data)
    code,entry=k6mod.build(str(ROOT/"c/k6/mod/txmicstate.c"))
    envelope=k6mod.image(code,entry,888,None,level=26)
    with pytest.raises(ValueError,match="API 1-2"):
        link.run_ram(envelope,timeout=6)
    result=link.run_ram(envelope,timeout=8,allow_higher_api=True)
    assert result["returned"] and result["result"]==-6,result
    assert result["ram"] is True and result["slot"] is None
    assert bytes(port.board.flash_data)==before
    assert not link.status()["transmitting"]
