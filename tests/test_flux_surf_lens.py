"""The K6 SURF geometric lens must stay byte-exact when reused on other boards.
These checks execute the real portable C policy, not an independently coded renderer.
SPDX-License-Identifier: MIT
"""
from __future__ import annotations

import ctypes
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PARAMS = ((82, 60201), (344, 11442), (520, 6458),
          (688, 4196), (906, 2620), (1070, 1925))
SPANS_HZ = (100_000, 250_000, 500_000, 1_000_000, 2_500_000, 5_000_000)


@pytest.fixture(scope="module")
def lens(tmp_path_factory):
    out = tmp_path_factory.mktemp("surf-lens") / "lens.so"
    source = """
#include <stdint.h>
#include "c/common/flux_surf_lens.h"
int offsets(uint16_t *p, unsigned span) {
    return flux_surf_lens_offsets(p, span);
}
uint32_t bin(uint32_t center, const uint16_t *p, unsigned i,
             uint32_t lo, uint32_t hi) {
    return flux_surf_lens_frequency(center, p, i, lo, hi);
}
"""
    subprocess.run(["cc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror",
                    "-shared", "-fPIC", "-I", str(ROOT), "-xc", "-",
                    "-o", str(out)], input=source, text=True, check=True)
    lib = ctypes.CDLL(str(out))
    lib.offsets.argtypes = [ctypes.POINTER(ctypes.c_uint16), ctypes.c_uint]
    lib.offsets.restype = ctypes.c_int
    lib.bin.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint16),
                        ctypes.c_uint, ctypes.c_uint32, ctypes.c_uint32]
    lib.bin.restype = ctypes.c_uint32
    return lib


@pytest.mark.parametrize("index", range(6))
def test_original_k6_offsets_and_frequency_bins(lens, index):
    """Compare against K6's independently recorded fixed-point policy."""
    k, g0 = PARAMS[index]
    g, expected = g0, [0]
    for _ in range(31):
        g += g * k >> 12
        expected.append(max(expected[-1] + 1, (g - g0 + 128) >> 8))
    off = (ctypes.c_uint16 * 32)()
    assert lens.offsets(off, index) == 1
    assert list(off) == expected
    assert expected[31] * 500 == SPANS_HZ[index]
    assert abs(expected[8] * 500 - 20_000) <= 500
    center = 439_500_000
    for i in range(63):
        d = abs(i - 31)
        hz = center + (1 if i >= 31 else -1) * expected[d] * 500
        assert lens.bin(center, off, i, 400_000_000, 520_000_000) == hz


def test_fail_closed_on_invalid_span_and_band_edges(lens):
    off = (ctypes.c_uint16 * 32)()
    assert lens.offsets(None, 0) == 0
    assert lens.offsets(off, 6) == 0
    assert lens.offsets(off, 0) == 1
    assert lens.bin(146_520_000, off, 31, 146_000_000, 147_000_000) == 146_520_000
    assert lens.bin(146_520_000, off, 0, 146_500_000, 147_000_000) == 0
    assert lens.bin(146_520_000, off, 63, 146_000_000, 147_000_000) == 0
    assert lens.bin(146_520_000, off, 31, 147_000_000, 146_000_000) == 0
    assert lens.bin(0xffffffff, off, 62, 0, 0xffffffff) == 0
    assert lens.bin(0, off, 0, 0, 0xffffffff) == 0
    assert lens.bin(146_520_000, None, 31, 0, 0xffffffff) == 0


def test_both_backend_sources_use_shared_lens():
    k6 = (ROOT / "c/k6/mod/surf.c").read_text()
    uv = (ROOT / "radios/uv21-reference/flux_panel.c").read_text()
    assert "FLUX_SURF_LENS_OFFSETS_VALID(s->off, s->si)" in k6
    assert "flux_surf_lens_frequency_valid(s->cen, s->off" in k6
    assert "flux_surf_lens_offsets(offsets,0u)" in uv
    assert "flux_surf_lens_frequency(hz,offsets,i,lo,hi)" in uv
    assert "SCAN_BINS FLUX_SURF_LENS_BINS" in uv
