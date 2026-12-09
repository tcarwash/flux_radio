"""Native unit tests for the K6 SURF confirmed-peak policy on all CPU targets.
The C header itself is compiled, rather than reimplementing its behavior in Python.
SPDX-License-Identifier: MIT
"""
from __future__ import annotations
import ctypes
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


class Peak(ctypes.Structure):
    _fields_ = [
        ("f", ctypes.c_uint32),
        ("w", ctypes.c_uint16),
        ("h", ctypes.c_uint8),
        ("bad", ctypes.c_uint8),
    ]


@pytest.fixture(scope="module")
def policy(tmp_path_factory):
    out = tmp_path_factory.mktemp("flux-surf-peaks") / "peaks.so"
    src = """
#include <stdint.h>
#include "c/common/flux_surf_peaks.h"
unsigned item_size(void) { return sizeof(flux_surf_peak_t); }
int candidate(const uint8_t *p, unsigned n, unsigned i, unsigned floor) {
    return flux_surf_is_peak(p,n,i,floor);
}
unsigned floorq(const uint8_t *p, uint8_t *scratch, unsigned n, unsigned prior) {
    return flux_surf_floor_quartile(p,scratch,n,prior);
}
void plateau(const uint8_t *p, unsigned n, unsigned i, unsigned center,
             unsigned inner, unsigned *left, unsigned *right) {
    flux_surf_peak_plateau(p,n,i,center,inner,left,right);
}
void heard(flux_surf_peak_t *p, unsigned n, uint32_t hz, uint32_t step,
           uint16_t step_units) {
    flux_surf_peak_heard(p,n,hz,step,step_units);
}
int good(flux_surf_peak_t *p, unsigned n, uint32_t hz, uint32_t step) {
    return flux_surf_peak_good(p,n,hz,step);
}
void fall(flux_surf_peak_t *p, unsigned n, uint32_t steps) {
    flux_surf_peak_decay(p,n,steps);
}
"""
    subprocess.run(
        ["cc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror",
         "-shared", "-fPIC", "-I", str(ROOT), "-xc", "-", "-o", str(out)],
        input=src, text=True, check=True,
    )
    lib = ctypes.CDLL(str(out))
    u8ptr = ctypes.POINTER(ctypes.c_uint8)
    u32ptr = ctypes.POINTER(ctypes.c_uint32)
    peakptr = ctypes.POINTER(Peak)
    lib.item_size.restype = ctypes.c_uint
    lib.candidate.argtypes = [u8ptr, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint]
    lib.candidate.restype = ctypes.c_int
    lib.floorq.argtypes = [u8ptr, u8ptr, ctypes.c_uint, ctypes.c_uint]
    lib.floorq.restype = ctypes.c_uint
    lib.plateau.argtypes = [u8ptr, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint,
                            ctypes.c_uint, u32ptr, u32ptr]
    lib.heard.argtypes = [peakptr, ctypes.c_uint, ctypes.c_uint32,
                          ctypes.c_uint32, ctypes.c_uint16]
    lib.good.argtypes = [peakptr, ctypes.c_uint, ctypes.c_uint32, ctypes.c_uint32]
    lib.good.restype = ctypes.c_int
    lib.fall.argtypes = [peakptr, ctypes.c_uint, ctypes.c_uint32]
    return lib


def test_record_layout_unchanged(policy):
    assert policy.item_size() == ctypes.sizeof(Peak) == 8


def test_floor_quartile_matches_original_k6_policy(policy):
    level = (ctypes.c_uint8 * 63)()
    scratch = (ctypes.c_uint8 * 63)()
    assert policy.floorq(level, scratch, 63, 91) == 91
    known = [20, 70, 0, 45, 90, 0, 80, 52, 31, 45, 46, 92, 73]
    for i, n in enumerate(known):
        level[i] = n
    n = sorted(v for v in known if v)
    assert policy.floorq(level, scratch, 63, 17) == n[len(n)//4]
    assert policy.floorq(None, scratch, 63, 55) == 55


def test_strict_left_nonstrict_right_ties_and_margin(policy):
    a = (ctypes.c_uint8 * 7)(0, 104, 110, 110, 0, 111, 100)
    # Peak at 3 (right-hand side wins ties), with threshold 100+6.
    assert policy.candidate(a, 7, 2, 100) == 0
    assert policy.candidate(a, 7, 3, 100) == 1
    assert policy.candidate(a, 7, 5, 100) == 1
    assert policy.candidate(a, 7, 0, 100) == 0
    assert policy.candidate(a, 7, 7, 100) == 0
    assert policy.candidate(None, 7, 3, 100) == 0
    assert policy.candidate(a, 7, 5, 106) == 0


def test_passband_plateau_expands_inside_detail_lens_only(policy):
    a = (ctypes.c_uint8 * 63)()
    a[30], a[31], a[32], a[33] = 108, 110, 109, 105
    lo, hi = ctypes.c_uint(), ctypes.c_uint()
    policy.plateau(a, 63, 31, 31, 8, ctypes.byref(lo), ctypes.byref(hi))
    assert (lo.value, hi.value) == (30, 32)
    a[22], a[23] = 109, 110
    policy.plateau(a, 63, 23, 31, 8, ctypes.byref(lo), ctypes.byref(hi))
    assert lo.value == 23  # Never expand outside the ±8-bin detail lens.


def test_settled_confirm_nearest_replacement_and_decay(policy):
    a = (Peak * 3)()
    policy.heard(a, 3, 146_520_000, 5_000, 10)
    assert (a[0].f, a[0].w, a[0].h, a[0].bad) == (
        146_520_000, 10, 64, 0
    )
    assert policy.good(a, 3, 146_522_500, 5_000) == 1
    assert policy.good(a, 3, 146_522_501, 5_000) == 0
    policy.heard(a, 3, 146_521_000, 5_000, 10)
    assert a[0].f == 146_520_000  # within channel, same caret retained
    policy.heard(a, 3, 162_550_000, 5_000, 10)
    assert a[1].f == 162_550_000
    a[1].bad = 6
    assert policy.good(a, 3, 162_550_000, 5_000) == 0
    policy.heard(a, 3, 162_550_000, 5_000, 10)
    assert a[1].bad == 0
    policy.fall(a, 3, 32)
    assert [a[i].h for i in range(3)] == [32, 32, 0]
    policy.fall(a, 3, 255)
    assert all(p.h == 0 for p in a)


def test_record_replacement_preserves_k6_first_lowest_tie(policy):
    a = (Peak * 2)(Peak(440_600_000, 10, 50, 0),
                    Peak(441_200_000, 10, 50, 0))
    policy.heard(a, 2, 146_520_000, 5_000, 10)
    assert a[0].f == 146_520_000
    assert a[1].f == 441_200_000


def test_k6_module_uses_shared_peak_policy():
    src = (ROOT / "c/k6/mod/surf.c").read_text()
    for name in ("flux_surf_is_peak", "flux_surf_floor_quartile",
                 "flux_surf_peak_heard", "flux_surf_peak_good",
                 "flux_surf_peak_decay", "flux_surf_peak_plateau"):
        assert name in src
