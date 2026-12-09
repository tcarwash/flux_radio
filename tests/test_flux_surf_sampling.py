"""Native tests of the shared K6/UV-21 wide-bin acquisition schedule.

Only the policy is tested here. RF reads remain with target adapters.
SPDX-License-Identifier: MIT
"""
import ctypes as C
import subprocess
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]


class Plan(C.Structure):
    _fields_ = [("next_hz", C.c_uint32),
                ("end_hz", C.c_uint32),
                ("step_hz", C.c_uint32)]


@pytest.fixture(scope="module")
def sampler(tmp_path_factory):
    out = tmp_path_factory.mktemp("surf-sampling") / "sampling.so"
    source = r"""
#include "c/common/flux_surf_sampling.h"
flux_surf_sample_plan_t begin(uint32_t a,uint32_t b,uint32_t c,uint32_t s) {
  return flux_surf_sample_plan(a,b,c,s);
}
uint32_t next(flux_surf_sample_plan_t *p) {return flux_surf_sample_next(p);}
int coverage(uint32_t hz,const uint16_t *off,unsigned i,uint32_t lo,uint32_t hi,
             uint32_t *left,uint32_t *right) {
  return flux_surf_sample_coverage(hz,off,i,lo,hi,left,right);
}
int offsets(uint16_t *off,unsigned span) {
  return flux_surf_lens_offsets(off,span);
}
"""
    subprocess.run(["cc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror",
                    "-shared", "-fPIC", "-I", str(ROOT), "-xc", "-", "-o", str(out)],
                   input=source, text=True, check=True)
    lib = C.CDLL(str(out))
    lib.begin.argtypes = [C.c_uint32] * 4
    lib.begin.restype = Plan
    lib.next.argtypes = [C.POINTER(Plan)]
    lib.next.restype = C.c_uint32
    lib.offsets.argtypes = [C.POINTER(C.c_uint16), C.c_uint]
    lib.offsets.restype = C.c_int
    lib.coverage.argtypes = [C.c_uint32, C.POINTER(C.c_uint16), C.c_uint,
                             C.c_uint32, C.c_uint32, C.POINTER(C.c_uint32),
                             C.POINTER(C.c_uint32)]
    lib.coverage.restype = C.c_int
    return lib


def collect(lib, plan):
    values = []
    for _ in range(2000):
        hz = lib.next(C.byref(plan))
        if not hz:
            return values
        values.append(hz)
    pytest.fail("unbounded sampling plan")


def test_narrow_bin_is_exactly_one_center_read(sampler):
    assert collect(sampler, sampler.begin(440_000_000, 440_012_500,
                                          440_006_250, 20_000)) == [440_006_250]
    assert collect(sampler, sampler.begin(440_000_000, 440_020_000,
                                          440_010_000, 20_000)) == [440_010_000]
    assert collect(sampler, sampler.begin(20, 20, 20, 20_000)) == [20]


def test_wide_bin_original_k6_half_step_spacing_and_end_exclusive(sampler):
    plan = sampler.begin(440_000_000, 440_069_000, 440_034_500, 20_000)
    assert (plan.step_hz, plan.end_hz) == (20_000, 440_069_000)
    assert collect(sampler, plan) == [
        440_010_000, 440_030_000, 440_050_000]


def test_can_cancel_after_any_subsample_without_touching_rf(sampler):
    plan = sampler.begin(145_000_000, 145_100_000, 145_050_000, 20_000)
    assert sampler.next(C.byref(plan)) == 145_010_000
    # Caller may abandon after a key, power-off or lost receiver lease.
    assert plan.next_hz == 145_030_000
    assert collect(sampler, plan) == [
        145_030_000, 145_050_000, 145_070_000, 145_090_000]


def test_overflow_and_invalid_schedule_are_bounded(sampler):
    assert collect(sampler, sampler.begin(0xfffffff0, 0xffffffff,
                                          0xfffffff8, 32)) == [0xfffffff8]
    assert collect(sampler, sampler.begin(0xffffffe0, 0xffffffff,
                                          0xfffffff0, 20)) == [0xffffffea, 0xfffffffe]
    assert collect(sampler, sampler.begin(4000, 5000, 4500, 0)) == [4500]
    assert not collect(sampler, sampler.begin(0, 100000, 0, 20000))


def test_lens_coverage_agrees_with_k6_half_step_geometry(sampler):
    off = (C.c_uint16 * 32)()
    for span in range(6):
        assert sampler.offsets(off, span)
        for i in range(63):
            center = 440_000_000
            left, right = C.c_uint32(), C.c_uint32()
            assert sampler.coverage(center, off, i, 400_000_000, 520_000_000,
                                    C.byref(left), C.byref(right))
            distance = abs(i - 31)
            nominal = center + (1 if i >= 31 else -1) * 500 * off[distance]
            outer = 500 * (off[distance + 1] - off[distance]) if distance < 31 else (
                500 * (off[31] - off[30]))
            inner = 500 * (off[distance] - off[distance - 1]) if distance else outer
            assert left.value == nominal - (outer if i < 31 else inner) // 2
            assert right.value == nominal + (inner if i < 31 else outer) // 2
            plan = sampler.begin(left.value, right.value, nominal, 20_000)
            positions = collect(sampler, plan)
            assert positions and all(left.value <= p < right.value for p in positions)
            assert len(positions) <= (right.value-left.value) // 20_000 + 2
            # UV-21 stores signed 250-Hz deltas to save 126 B SRAM.
            # The lens and half-bin sample positions must round-trip
            # exactly, including the widest +/-5-MHz span.
            for p in positions:
                delta = p - center
                assert delta % 250 == 0
                assert -32768 <= delta // 250 <= 32767
                assert center + 250 * (delta // 250) == p


def test_invalid_lens_bins_cannot_read_outside_range(sampler):
    off = (C.c_uint16 * 32)()
    assert sampler.offsets(off, 0)
    l, r = C.c_uint32(), C.c_uint32()
    assert sampler.coverage(440_000_000, off, 63, 400_000_000, 520_000_000,
                            C.byref(l), C.byref(r)) == 0
    assert sampler.coverage(440_000_000, off, 0, 440_000_000, 520_000_000,
                            C.byref(l), C.byref(r)) == 0


def test_real_backends_use_common_plan_and_strongest_position():
    k6 = (ROOT / "c/k6/mod/surf.c").read_text()
    uv = (ROOT / "radios/uv21-reference/flux_panel.c").read_text()
    assert "flux_surf_sample_plan(" in k6 and "flux_surf_sample_next(" in k6
    assert "flux_surf_sample_coverage(" in uv
    assert "flux_surf_sample_plan(" in uv and "flux_surf_sample_next(" in uv
    assert "scan_best_delta[a]" in uv and "scan_best_delta[z]" in uv
    assert "static int16_t scan_best_delta[SCAN_BINS]" in uv
