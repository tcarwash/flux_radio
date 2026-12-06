"""Strict K6 GP0 raw RF test at current 446.000MHz FM VFO, offline only."""
from pathlib import Path
import ctypes as C
import subprocess
import pytest

from modem import k6mod
from tools.k6_gp0_popcount_air_rx import RtlReceiver, capture_iq, QUALIFIED_HZ_OPTIONS

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/"c/k6/mod/gp0_popcount_air_tx.c"
HOST=ROOT/"tests/data/k6/gp0_popcount_air_host.c"


@pytest.mark.parametrize("pga_code", (0,9,11,12))
def test_446_compiled_module_requires_guard_and_fits_compact_arena(pga_code):
    code,entry=k6mod.build(str(SRC),cflags=[
        *k6mod.CFLAGS,f"-DGPRAW_PGA_CODE={pga_code}",
        "-DGPRAW_TEST_HZ=446000000u"])
    assert 0<len(code)<2500
    assert entry==k6mod.bin_entry(code)
    assert k6mod.module_name(code)==("GP0 RAW AIR" if pga_code==0 else "GP0 PGA RAW")
    scratch=12800-1040-24-len(code)
    assert scratch>644+4096+66


def test_invalid_compiled_frequency_fails_before_code_generation():
    with pytest.raises(subprocess.CalledProcessError):
        k6mod.build(str(SRC),cflags=[
            *k6mod.CFLAGS,"-DGPRAW_TEST_HZ=445000000u"])


def test_rx_only_monitor_rejects_wrong_frequency_before_usb():
    assert QUALIFIED_HZ_OPTIONS == (443_500_000,446_000_000)
    with pytest.raises(ValueError,match="known K6 dummy-load"):
        RtlReceiver(freq_hz=445_000_000)
    with pytest.raises(ValueError,match="known 443.500 or 446.000"):
        capture_iq(None,4.0,fine_offset_hz=-31300,rf_hz=445_000_000)


def test_capture_preserves_446_rf_metadata_and_no_rig_control():
    class ZeroRX:
        def read(self,n):return bytes([128,128])*(n//2)
    result,meta=capture_iq(ZeroRX(),4.0,fine_offset_hz=-31300,rf_hz=446_000_000)
    assert meta['rx_only'] is True
    assert meta['rf_center_hz']==446_000_000
    assert meta['if_offset_hz']==125000
    assert result.size>=4*128000


def test_default_vfo_constant_preserved():
    source=SRC.read_text()
    receiver=(ROOT/"tools/k6_gp0_popcount_air_rx.py").read_text()
    assert "#define GPRAW_TEST_HZ 443500000u" in source
    assert "GPRAW_TEST_HZ != 446000000u" in source
    assert '446.000MHz DUMMY LOAD' in source
    assert "p.add_argument(\"--freq-hz\"" in receiver
