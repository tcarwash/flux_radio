"""TX-29 (EXP-A) open-loop PA-bias (REG_19[3:0]) envelope & CW-edge OFFLINE tests.

Compiles c/k6/mod/tx29_openloop_env_probe.c for Cortex-M0 PIC, runs it on Unicorn
against a stateful 0x4829 model with 96 MHz TIM17 MMIO, and scores the resulting
synthetic RF IQ through tools/k6_tx29_openloop_env_analyze.py.

Passing these tests proves offline firmware safety, register restoration, timing,
and analyzer discrimination ONLY — not physical FD6818B RF behavior.
SPDX-License-Identifier: MIT
"""
from __future__ import annotations

from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "tools")]

from modem import k6mod  # noqa: E402
from test_k6_i2s import START, k6_clock, need_clang, rssi_reg, run  # noqa: E402
import k6_tx29_openloop_env_analyze as tx29  # noqa: E402

SRC = ROOT / "c/k6/mod/tx29_openloop_env_probe.c"
HZ = 433_500_000


def wrap(
    tmp_path: Path,
    *,
    bench: bool = True,
    rf: bool = False,
    fixture: bool = True,
    watchdog: bool = True,
    hz: int = HZ,
) -> Path:
    p = tmp_path / f"tx29_b{int(bench)}_rf{int(rf)}_{hz}.c"
    p.write_text(
        f"#define TX29_BENCH_ENABLE {int(bench)}\n"
        f"#define TX29_RF_ENABLE {int(rf)}\n"
        f"#define TX29_FIXTURE_ACK {int(fixture)}\n"
        f"#define TX29_WATCHDOG_ACK {int(watchdog)}\n"
        f"#define TX29_HZ {hz}u\n"
        f'#include "{SRC}"\n',
        encoding="utf-8",
    )
    return p


def baseline_regs() -> dict:
    return {
        **START,
        0x00: 0x4829,
        0x19: 0x1041,  # FD6818B default PA bias (low nibble 0x1)
        0x30: 0xBFF1,
        0x67: rssi_reg(-120),
    }


@need_clang
def test_default_build_is_tiny_and_inert():
    code, entry = k6mod.build(str(SRC))
    assert entry == 0 and 0 < len(code) < 256
    tx = {}
    ret, said, _, _ = run(baseline_regs(), level=3, src=str(SRC), rx_hz=HZ, tx=tx)
    assert ret == -9
    assert said and said[-1].startswith("tx29 inert")
    assert tx.get("w", []) == [] and tx.get("log", []) == []


@need_clang
@pytest.mark.parametrize(
    "kwargs",
    [
        {"bench": True, "rf": True, "fixture": False, "watchdog": True},
        {"bench": True, "rf": True, "fixture": True, "watchdog": False},
        {"bench": True, "rf": False, "hz": 146_560_000},
    ],
)
def test_compile_time_safety_gates(tmp_path, kwargs):
    bad = wrap(tmp_path, **kwargs)
    with pytest.raises(Exception):
        k6mod.build(str(bad))


@need_clang
@pytest.mark.parametrize(
    "mut,rx_hz,expected_ret",
    [
        ({0x00: 0x4819}, HZ, -6),
        ({}, 144_390_000, -2),
        ({0x30: 0xC1FE}, HZ, -2),
        ({0x67: rssi_reg(-70)}, HZ, -7),
    ],
)
def test_runtime_preflight_refusals(tmp_path, mut, rx_hz, expected_ret):
    src = wrap(tmp_path, rf=True)
    regs = {**baseline_regs(), **mut}
    tx = {}
    ret, _, _, _ = run(regs, level=3, src=str(src), rx_hz=rx_hz, tx=tx)
    assert ret == expected_ret
    assert tx.get("w", []) == [] and tx.get("log", []) == []


@need_clang
def test_midrun_key_abort_restores_reg19_and_unkeys(tmp_path):
    src = wrap(tmp_path, rf=True)
    before = baseline_regs()
    mmio, rcc, tim = k6_clock(read_ns=250)
    tx = {}
    ret, _, after, _ = run(
        before,
        src=str(src),
        level=3,
        rx_hz=HZ,
        tx=tx,
        mmio=mmio,
        keys=[(250_000, 350_000)],
        write_us=117,
    )
    assert ret == -4
    assert after[0x19] == before[0x19]
    assert tx["log"][-1][0] == "tx_off"
    assert rcc[0x18] == 0 and tim.get(0x00, 0) == 0


@need_clang
def test_midrun_power_switch_abort_restores_all(tmp_path):
    src = wrap(tmp_path, rf=True)
    before = baseline_regs()
    mmio, rcc, tim = k6_clock(read_ns=250)
    tx = {}
    ret, _, after, _ = run(
        before,
        src=str(src),
        level=3,
        rx_hz=HZ,
        tx=tx,
        mmio=mmio,
        power_off_us=300_000,
        write_us=117,
    )
    assert ret == -4
    assert after[0x19] == before[0x19]
    assert tx["log"][-1][0] == "tx_off"
    assert rcc[0x18] == 0 and tim.get(0x00, 0) == 0


@need_clang
@pytest.mark.parametrize("rf", [False, True])
def test_tx29_end_to_end_unicorn_and_cw_envelope_analysis(tmp_path, rf):
    src = wrap(tmp_path, rf=rf)
    code, entry = k6mod.build(str(src))
    assert entry == 0 and len(code) < 3072

    before = baseline_regs()
    mmio, rcc, tim = k6_clock(read_ns=250)
    tx = {}
    ret, said, after, _ = run(
        before,
        src=str(src),
        level=3,
        rx_hz=HZ,
        tx=tx,
        mmio=mmio,
        write_us=10,  # fast-SPI timing regime for crisp 500 Hz + 5 ms CW ramps
    )
    # Expected REG_19 writes: 11 (E1) + (8+32+80) (E2) + (3 start + 16 ramps) (E3) = 150.
    assert ret == 150
    assert any(s.startswith("tx29 ok orig=1041 wr=150") for s in said)
    # Exact register & peripheral restore.
    assert after[0x19] == before[0x19]
    assert rcc[0x18] == 0 and tim.get(0x00, 0) == 0
    # Upper bits [15:4] of REG_19 must NEVER be altered during any write.
    reg19_writes = [(float(us), int(v)) for r, v, us in tx["w"] if r == 0x19]
    assert len(reg19_writes) == 151  # 150 experiment writes + 1 restore
    assert all((v & 0xFFF0) == 0x1040 for _, v in reg19_writes)
    # Must complete well inside the 1800 ms TX lease.
    t_on = next(us for name, _, us in tx["log"] if name == "tx_on")
    t_off = next(us for name, _, us in tx["log"] if name == "tx_off")
    assert (t_off - t_on) < 1_100_000

    if rf:
        iq, meta = tx29.synth_iq_from_trace(tx["log"], reg19_writes, ampm_deg_full=12.0)
        res = tx29.analyze_iq(iq, meta["fs"], t0_us=meta["t_start_us"])
        assert res["passed"], res
        assert res["e1_monotonic"] and res["e1_dyn_range_db"] > 18.0
        assert 9.0 <= res["e1_ampm_span_deg"] <= 15.0
        assert res["e2_retention"]["200Hz"] > 0.85
        assert res["e2_retention"]["500Hz"] > 0.70
        assert res["e3_fall_ms"]["cosine_5ms"] > res["e3_fall_ms"]["hard"] + 2.0
        assert res["e3_sideband_dbc"]["cosine_5ms"] < res["e3_sideband_dbc"]["hard"] - 5.0

        # Negative control 1: latched REG_19 (writes ignored) MUST fail.
        iq_latched, meta_l = tx29.synth_iq_from_trace(tx["log"], reg19_writes, latched=True)
        res_l = tx29.analyze_iq(iq_latched, meta_l["fs"], t0_us=meta_l["t_start_us"])
        assert not res_l["passed"] and not res_l["e1_monotonic"]

        # Negative control 2: ~94 Hz APC oscillation ripple MUST fail E0 stability gate.
        iq_osc, meta_o = tx29.synth_iq_from_trace(tx["log"], reg19_writes, osc_ripple=0.35)
        res_o = tx29.analyze_iq(iq_osc, meta_o["fs"], t0_us=meta_o["t_start_us"])
        assert not res_o["passed"] and res_o["e0_ripple_db"] > 3.0
