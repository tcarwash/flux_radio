"""K6's actual lens refinement decision compiled from shared C policy.

The returned indices locate strongest RF reads in caller-owned storage;
no tuning, timing, speaker or PTT operations are in this helper.
SPDX-License-Identifier: MIT
"""
import ctypes as C
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def policy(tmp_path_factory):
    out = tmp_path_factory.mktemp("surf-refine") / "refine.so"
    source = r"""
#include "c/common/flux_surf_peaks.h"
int refine(const uint8_t *v,const uint16_t *off,unsigned radius,
           uint32_t center,uint32_t lo,uint32_t hi,uint32_t limit,
           unsigned *left,unsigned *right) {
  return flux_surf_peak_refine_bins(v,off,63,31,radius,center,lo,hi,limit,
                                    left,right);
}
int lens(uint16_t *off,unsigned span) {
  return flux_surf_lens_offsets(off,span);
}
"""
    subprocess.run(["cc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror",
                    "-shared", "-fPIC", "-I", str(ROOT), "-xc", "-", "-o", str(out)],
                   input=source, text=True, check=True)
    lib = C.CDLL(str(out))
    lib.refine.argtypes = [C.POINTER(C.c_uint8), C.POINTER(C.c_uint16),
                           C.c_uint, C.c_uint32, C.c_uint32, C.c_uint32,
                           C.c_uint32, C.POINTER(C.c_uint), C.POINTER(C.c_uint)]
    lib.refine.restype = C.c_int
    lib.lens.argtypes = [C.POINTER(C.c_uint16), C.c_uint]
    lib.lens.restype = C.c_int
    return lib


def run(lib, levels, span=0, radius=8, limit=20000,
        center=440_000_000, band=(400_000_000, 520_000_000)):
    off = (C.c_uint16 * 32)()
    assert lib.lens(off, span)
    v = (C.c_uint8 * 63)(*levels)
    l, r = C.c_uint(99), C.c_uint(99)
    found = lib.refine(v, off, radius, center, *band, limit,
                       C.byref(l), C.byref(r))
    return (l.value, r.value) if found else None


def test_center_or_quiet_lens_is_not_refined(policy):
    levels = [30] * 63
    assert run(policy, levels) is None
    levels[31] = 80
    assert run(policy, levels) is None
    levels[31], levels[34] = 76, 77  # only +1 above center
    assert run(policy, levels) is None


def test_off_center_signal_and_flat_top_midpoint(policy):
    levels = [30] * 63
    levels[31] = 55
    levels[34], levels[35], levels[36] = 77, 78, 76
    assert run(policy, levels) == (34, 36)
    # K6 treats +2 dB neighbors as part of the same FM-wide plateau.
    levels[33] = 76
    assert run(policy, levels) == (33, 36)


def test_refine_stays_in_requested_lens_and_width(policy):
    levels = [30] * 63
    levels[31] = 52
    levels[40] = 95  # outside the +/-8 inner lens
    assert run(policy, levels) is None
    levels[38] = 88
    assert run(policy, levels) is not None
    assert run(policy, levels, limit=5000) is None
    assert run(policy, levels, radius=3) is None


def test_valid_rx_band_edge_filters_candidates(policy):
    levels = [30] * 63
    levels[31] = 50
    levels[35] = 70
    assert run(policy, levels) is not None
    # The right-hand station would require tuning beyond band edge.
    assert run(policy, levels, center=520_000_000) is None
    # An invalid band is rejected, rather than producing a fake hint.
    assert run(policy, levels, band=(520_000_000, 400_000_000)) is None


def test_shared_refinement_used_by_both_target_adapters():
    k6 = (ROOT / "c/k6/mod/surf.c").read_text()
    uv = (ROOT / "radios/uv21-reference/flux_panel.c").read_text()
    assert "flux_surf_peak_refine_bins(" in k6
    assert "flux_surf_peak_refine_bins(" in uv
    assert "scan_best_delta[refine_a]" in uv
    assert "raster(s, f) == s->cen" in k6
