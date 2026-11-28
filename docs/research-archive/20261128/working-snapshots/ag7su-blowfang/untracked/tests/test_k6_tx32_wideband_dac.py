"""TX-32 (EXP-B) Wideband Signed DC Frequency DAC OFFLINE tests.

Compiles c/k6/mod/tx32_wideband_dac_probe.c for Cortex-M0 PIC, runs it on Unicorn
against a stateful 0x4829 model, and scores the synthesized FM IQ through
tools/k6_tx32_wideband_dac_analyze.py (including droop and latched-REG_59<9>
discriminators).

Passing these tests proves offline firmware safety, timing, restoration, and
decoder logic ONLY — not physical FD6818B RF behavior.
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
import k6_tx32_wideband_dac_analyze as tx32  # noqa: E402

SRC = ROOT / "c/k6/mod/tx32_wideband_dac_probe.c"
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
    p = tmp_path / f"tx32_b{int(bench)}_rf{int(rf)}_{hz}.c"
    p.write_text(
        f"#define TX32_BENCH_ENABLE {int(bench)}\n"
        f"#define TX32_RF_ENABLE {int(rf)}\n"
        f"#define TX32_FIXTURE_ACK {int(fixture)}\n"
        f"#define TX32_WATCHDOG_ACK {int(watchdog)}\n"
        f"#define TX32_HZ {hz}u\n"
        f'#include "{SRC}"\n',
        encoding="utf-8",
    )
    return p


def baseline_regs() -> dict:
    return {
        **START,
        0x00: 0x4829,
        0x07: 0x0000,
        0x2E: 0x0204,
        0x30: 0xBFF1,
        0x3F: 0x0000,
        0x40: 0x3516,
        0x51: 0x0000,
        0x58: 0x0000,
        0x59: 0x0028,
        0x5A: 0x1111,
        0x5B: 0x2222,
        0x5C: 0x5665,
        0x5D: 0x0F00,
        0x67: rssi_reg(-120),
        0x70: 0x0000,
        0x72: 0x3065,
    }


@need_clang
def test_default_build_is_tiny_and_inert():
    code, entry = k6mod.build(str(SRC))
    assert entry == 0 and 0 < len(code) < 256
    tx = {}
    ret, said, _, _ = run(baseline_regs(), level=3, src=str(SRC), rx_hz=HZ, tx=tx)
    assert ret == -9
    assert said and said[-1].startswith("tx32 inert")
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
        ({0x3F: 0x2000}, HZ, -8),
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
def test_midrun_key_abort_restores_all_registers(tmp_path):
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
        keys=[(260_000, 360_000)],
        write_us=117,
    )
    assert ret == -4
    for reg in (0x07, 0x2E, 0x3F, 0x40, 0x51, 0x58, 0x59, 0x5A, 0x5B, 0x5C, 0x5D, 0x70, 0x72):
        assert after[reg] == before[reg], f"REG_{reg:02X} not restored"
    assert tx["log"][-1][0] == "tx_off"
    assert rcc[0x18] == 0 and tim.get(0x00, 0) == 0


@need_clang
@pytest.mark.parametrize("rf", [False, True])
def test_tx32_end_to_end_unicorn_and_independent_8fsk_chirp_decode(tmp_path, rf):
    src = wrap(tmp_path, rf=rf)
    code, entry = k6mod.build(str(src))
    assert entry == 0 and len(code) < 4096

    before = baseline_regs()
    mmio, rcc, tim = k6_clock(read_ns=250)
    tx = {}
    write_us = 117
    ret, said, after, _ = run(
        before,
        src=str(src),
        level=3,
        rx_hz=HZ,
        tx=tx,
        mmio=mmio,
        write_us=write_us,
    )
    # Events: 1 (B0) + 5 (B1) + 8 (B2) + 56 (B3a) + 32 (B3b) + 1 (B3c) = 103.
    assert ret == 103
    assert any(s.startswith("tx32 ok ev=103") for s in said)

    # Verify 64 x 0xFFFF FIFO preload and exact restore of every touched register.
    fifo_words = [v for r, v, _ in tx["w"] if r == 0x5F]
    assert len(fifo_words) == 64 and all(w == 0xFFFF for w in fifo_words)
    for reg in (0x07, 0x2E, 0x3F, 0x40, 0x51, 0x58, 0x59, 0x5A, 0x5B, 0x5C, 0x5D, 0x70, 0x72):
        assert after[reg] == before[reg], f"REG_{reg:02X} not restored"
    assert rcc[0x18] == 0 and tim.get(0x00, 0) == 0

    # Must finish well inside the 1800 ms TX lease.
    t_on = next(us for name, _, us in tx["log"] if name == "tx_on")
    t_off = next(us for name, _, us in tx["log"] if name == "tx_off")
    assert (t_off - t_on) < 1_050_000

    if rf:
        # 1. Ideal live model (both REG_59<9> live AND differential bias active).
        iq, meta = tx32.synth_iq_from_trace(tx["w"], reg59_inv_live=True)
        res = tx32.analyze_iq(
            iq,
            meta["fs"],
            b0_start_us=meta["b0_start_us"],
            write_overhead_ms=write_us * 1e-3,
        )
        assert res["passed"], res
        assert res["b0_droop_ratio"] > 0.98
        assert res["b1_reg59_inv_live"] is True
        assert res["b2_monotonic"] and res["b2_crosses_zero"]
        assert res["b3_crc_ok"] and res["b3_decoded_msg"] == "FLUX-TX32-DAC"
        assert res["b3_chirp_r2"] > 0.995
        assert 0.90 <= res["b3_zoom_ratio"] <= 0.98

        # 2. Latched REG_59<9>: B1 cleanly flags False, YET differential Path 1B
        # (B2 + B3 8-FSK + chirp) STILL decodes FLUX-TX32-DAC bit-perfect!
        iq_lat, meta_lat = tx32.synth_iq_from_trace(tx["w"], reg59_inv_live=False)
        res_lat = tx32.analyze_iq(
            iq_lat,
            meta_lat["fs"],
            b0_start_us=meta_lat["b0_start_us"],
            write_overhead_ms=write_us * 1e-3,
        )
        assert res_lat["b1_reg59_inv_live"] is False
        assert res_lat["passed"] and res_lat["b3_crc_ok"]
        assert res_lat["b3_decoded_msg"] == "FLUX-TX32-DAC"

        # 3. Negative control: heavy FSK DC droop (30 ms HPF) MUST fail.
        iq_droop, meta_d = tx32.synth_iq_from_trace(tx["w"], droop_tau_ms=30.0)
        res_d = tx32.analyze_iq(
            iq_droop,
            meta_d["fs"],
            b0_start_us=meta_d["b0_start_us"],
            write_overhead_ms=write_us * 1e-3,
        )
        assert not res_d["passed"] and res_d["b0_droop_ratio"] < 0.30
