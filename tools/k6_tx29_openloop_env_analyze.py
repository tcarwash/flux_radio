#!/usr/bin/env python3
"""TX-29 (EXP-A) open-loop PA-bias (REG_19[3:0]) envelope & CW-edge analyzer.

Supports both:
  1. Synthetic complex RF IQ rendering from Cortex-M0 Unicorn register/PA logs
     (for offline verification of c/k6/mod/tx29_openloop_env_probe.c, including
     negative controls such as latched REG_19 or ~90 Hz APC oscillation), and
  2. Independent scoring of conducted RTL-SDR complex IQ (.npy / .cu8) captures.

Measures:
  - E0 baseline ripple (dB) and hard PA-off fall time / leakage floor,
  - E1 REG_19[3:0] 10-level monotonicity, dynamic range (dB), and AM-PM phase shift,
  - E2 fast envelope contrast retention at 50 Hz, 200 Hz, and 500 Hz,
  - E3 CW dah falling-edge 90-10% duration and 500-2000 Hz key-click sideband
    reduction (hard cut vs. linear vs. raised-cosine REG_19 ramp).

SPDX-License-Identifier: MIT
"""
from __future__ import annotations

import argparse
import json
from typing import Dict, List, Sequence, Tuple

import numpy as np

E1_CODES = (1, 0, 2, 4, 6, 8, 10, 12, 14, 15, 1)
E2_FREQS_HZ = (50.0, 200.0, 500.0)


def synth_iq_from_trace(
    pa_log: Sequence[Tuple[str, int, float]],
    reg19_writes: Sequence[Tuple[float, int]],
    *,
    fs: float = 64_000.0,
    carrier_hz: float = 4_000.0,
    latched: bool = False,
    tau_bias_us: float = 150.0,
    tau_pa_fall_us: float = 350.0,
    ampm_deg_full: float = 12.0,
    osc_ripple: float = 0.0,
    snr_db: float = 45.0,
    seed: int = 29,
) -> Tuple[np.ndarray, Dict[str, float]]:
    """Render complex baseband RF IQ from Unicorn tx_pa + REG_19 write logs."""
    t_end_us = max(
        [t for _, _, t in pa_log] + [t for t, _ in reg19_writes] + [0.0]
    ) + 25_000.0
    n = int(round(t_end_us * 1e-6 * fs))
    t_us = np.arange(n, dtype=np.float64) * (1e6 / fs)

    # Build piecewise-constant PA enable and REG_19[3:0] target arrays.
    pa_on = np.zeros(n, dtype=np.float64)
    cur_pa = 0.0
    pa_events = [(t, int(arg)) for name, arg, t in pa_log if name == "tx_pa"]
    tx_off_t = [t for name, _, t in pa_log if name == "tx_off"]
    for t in tx_off_t:
        pa_events.append((t, 0))
    pa_events.sort(key=lambda x: x[0])

    idx0 = 0
    for t_ev, val in pa_events:
        idx1 = min(n, max(idx0, int(round(t_ev * 1e-6 * fs))))
        pa_on[idx0:idx1] = cur_pa
        cur_pa = 1.0 if val else 0.0
        idx0 = idx1
    pa_on[idx0:] = cur_pa

    code_arr = np.ones(n, dtype=np.float64)  # default factory low nibble = 1
    if not latched:
        cur_code = 1.0
        idx0 = 0
        for t_ev, val in sorted(reg19_writes, key=lambda x: x[0]):
            idx1 = min(n, max(idx0, int(round(t_ev * 1e-6 * fs))))
            code_arr[idx0:idx1] = cur_code
            cur_code = float(val & 0x0F)
            idx0 = idx1
        code_arr[idx0:] = cur_code

    # Map REG_19[3:0] (0..15) to open-loop normalized RF voltage (0.08..1.00).
    v_bias_raw = 0.08 + 0.92 * (code_arr / 15.0)
    # 1-pole analog settling on bias DAC and PA gate.
    dt_us = 1e6 / fs
    a_bias = 1.0 - np.exp(-dt_us / max(tau_bias_us, 1.0))
    a_pa = 1.0 - np.exp(-dt_us / max(tau_pa_fall_us, 1.0))

    v_bias = np.empty(n, dtype=np.float64)
    v_pa = np.empty(n, dtype=np.float64)
    b = v_bias_raw[0]
    p = pa_on[0]
    for i in range(n):
        b += a_bias * (v_bias_raw[i] - b)
        p += a_pa * (pa_on[i] - p)
        v_bias[i] = b
        v_pa[i] = p

    # Leakage floor (-40 dB) when PA off while TX keyed; optional 94 Hz APC osc.
    env = v_pa * v_bias + (1.0 - v_pa) * 0.01
    if osc_ripple > 0.0:
        env *= 1.0 + osc_ripple * np.sin(2.0 * np.pi * 94.0 * t_us * 1e-6)

    phase = 2.0 * np.pi * carrier_hz * (t_us * 1e-6) + np.deg2rad(ampm_deg_full) * (v_bias - 0.08)
    sig = env * np.exp(1j * phase)

    rng = np.random.default_rng(seed)
    noise_std = 10.0 ** (-snr_db / 20.0) / np.sqrt(2.0)
    iq = (sig + noise_std * (rng.standard_normal(n) + 1j * rng.standard_normal(n))).astype(
        np.complex64
    )
    meta = {"fs": fs, "carrier_hz": carrier_hz, "t_start_us": float(pa_events[0][0] if pa_events else 0.0)}
    return iq, meta


def _measure_fall_ms(env_seg: np.ndarray, fs: float) -> float:
    """Measure 90% -> 10% amplitude fall time in milliseconds."""
    hi = float(np.median(env_seg[: max(10, int(0.01 * fs))]))
    lo = float(np.median(env_seg[-max(10, int(0.005 * fs)) :]))
    span = hi - lo
    if span <= 1e-6:
        return 0.0
    t90 = lo + 0.9 * span
    t10 = lo + 0.1 * span
    below90 = np.flatnonzero(env_seg <= t90)
    below10 = np.flatnonzero(env_seg <= t10)
    if len(below90) == 0 or len(below10) == 0:
        return 0.0
    i90 = int(below90[0])
    after = below10[below10 >= i90]
    if len(after) == 0:
        return 0.0
    return float((int(after[0]) - i90) * 1000.0 / fs)


def _sideband_dbc(iq_seg: np.ndarray, fs: float, carrier_hz: float) -> float:
    """Integrated 500-2000 Hz key-click sidebands relative to +/-250 Hz carrier."""
    n = len(iq_seg)
    t = np.arange(n, dtype=np.float64) / fs
    bb = iq_seg * np.exp(-1j * 2.0 * np.pi * carrier_hz * t)
    win = np.hanning(n)
    spec = np.abs(np.fft.fft(bb * win)) ** 2
    freqs = np.fft.fftfreq(n, d=1.0 / fs)
    af = np.abs(freqs)
    p_main = float(np.sum(spec[af <= 250.0]))
    p_sb = float(np.sum(spec[(af >= 500.0) & (af <= 2000.0)]))
    if p_main <= 1e-20:
        return 0.0
    return float(10.0 * np.log10(max(p_sb, 1e-20) / p_main))


def analyze_iq(
    iq: np.ndarray,
    fs: float,
    *,
    t0_us: float | None = None,
    carrier_hz: float | None = None,
    step_ms: float = 30.0,
) -> Dict[str, object]:
    """Independently score E0/E1/E2/E3 from raw complex RF IQ."""
    env = np.abs(iq).astype(np.float64)
    if t0_us is None:
        peak = float(np.percentile(env, 99.5))
        above = np.flatnonzero(env > 0.5 * peak)
        if len(above) == 0:
            raise ValueError("No RF burst detected")
        i0 = int(above[0])
    else:
        i0 = int(round(t0_us * 1e-6 * fs))

    # Estimate carrier frequency from first 50 ms steady E0 plateau via unwrapped phase fit.
    e0_a = i0 + int(0.005 * fs)
    e0_b = i0 + int(0.055 * fs)
    seg0 = iq[e0_a:e0_b]
    if carrier_hz is None:
        t0 = np.arange(len(seg0), dtype=np.float64) / fs
        unwrapped = np.unwrap(np.angle(seg0))
        slope_rad_s, _ = np.polyfit(t0, unwrapped, 1)
        carrier_hz = float(slope_rad_s / (2.0 * np.pi))

    # E0 ripple (90th / 10th percentile in dB).
    e0_env = env[e0_a:e0_b]
    e0_ripple_db = float(20.0 * np.log10(np.percentile(e0_env, 90) / max(np.percentile(e0_env, 10), 1e-9)))

    # Baseband mix for AM-PM phase measurement.
    t_all = np.arange(len(iq), dtype=np.float64) / fs
    bb = iq * np.exp(-1j * 2.0 * np.pi * carrier_hz * t_all)

    # E1 starts at t0 + 120 ms; 11 steps of step_ms (30 ms nominal).
    e1_start_ms = 120.0
    e1_amps: List[float] = []
    e1_phases_deg: List[float] = []
    for k in range(len(E1_CODES)):
        a = i0 + int(round((e1_start_ms + k * step_ms + 5.0) * 1e-3 * fs))
        b = i0 + int(round((e1_start_ms + (k + 1) * step_ms - 5.0) * 1e-3 * fs))
        e1_amps.append(float(np.median(env[a:b])))
        e1_phases_deg.append(float(np.rad2deg(np.angle(np.mean(bb[a:b])))))

    # Monotonicity across ascending codes {0,2,4,6,8,10,12,14,15} = indices 1..9.
    asc = e1_amps[1:10]
    monotonic = all(asc[j + 1] > asc[j] * 1.03 for j in range(len(asc) - 1))
    dyn_range_db = float(20.0 * np.log10(max(asc[-1], 1e-9) / max(asc[0], 1e-9)))
    ampm_span_deg = float(np.ptp(np.unwrap(np.deg2rad(e1_phases_deg[1:10]))) * 180.0 / np.pi)

    # E2 starts at t0 + 120 + 11*step_ms = 450 ms; 3 x 80 ms bursts at 50/200/500 Hz.
    # Search actual repetition frequency within +/-20% of nominal to absorb SPI write overhead
    # and MCU RC clock drift (matching TX-20 k6_apc_fast_analyze.py).
    e2_start_ms = e1_start_ms + len(E1_CODES) * step_ms
    e2_swings: Dict[str, float] = {}
    e2_obs_hz: Dict[str, float] = {}
    for idx, f_mod in enumerate(E2_FREQS_HZ):
        a = i0 + int(round((e2_start_ms + idx * 80.0 + 4.0) * 1e-3 * fs))
        b = i0 + int(round((e2_start_ms + (idx + 1) * 80.0 - 4.0) * 1e-3 * fs))
        seg = env[a:b] - float(np.mean(env[a:b]))
        t_s = np.arange(len(seg), dtype=np.float64) / fs
        grid = np.linspace(0.80 * f_mod, 1.05 * f_mod, 61)
        tones = np.exp(-1j * 2.0 * np.pi * np.outer(grid, t_s))
        amps = 2.0 * np.abs(np.mean(tones * seg[None, :], axis=1))
        best = int(np.argmax(amps))
        e2_swings[f"{int(f_mod)}Hz"] = float(amps[best])
        e2_obs_hz[f"{int(f_mod)}Hz"] = float(grid[best])

    ref_50 = max(e2_swings["50Hz"], 1e-9)
    e2_retention = {k: float(v / ref_50) for k, v in e2_swings.items()}

    # E3 starts at t0 + 450 + 240 = 690 ms; 3 x 60 ms dahs (40 ms mark + 20 ms gap).
    e3_start_ms = e2_start_ms + 240.0
    e3_names = ("hard", "linear_5ms", "cosine_5ms")
    e3_fall_ms: Dict[str, float] = {}
    e3_sb_dbc: Dict[str, float] = {}
    for k, name in enumerate(e3_names):
        da = i0 + int(round((e3_start_ms + k * 60.0 + 25.0) * 1e-3 * fs))
        db = i0 + int(round((e3_start_ms + k * 60.0 + 55.0) * 1e-3 * fs))
        e3_fall_ms[name] = _measure_fall_ms(env[da:db], fs)
        # Click sidebands over trailing half + gap (20..60 ms of dah window).
        sa = i0 + int(round((e3_start_ms + k * 60.0 + 20.0) * 1e-3 * fs))
        sb = i0 + int(round((e3_start_ms + k * 60.0 + 58.0) * 1e-3 * fs))
        e3_sb_dbc[name] = _sideband_dbc(iq[sa:sb], fs, carrier_hz)

    passed = (
        e0_ripple_db < 1.5
        and monotonic
        and dyn_range_db >= 12.0
        and e2_retention["200Hz"] >= 0.70
        and e2_retention["500Hz"] >= 0.50
        and e3_fall_ms["cosine_5ms"] >= 2.5
        and e3_fall_ms["cosine_5ms"] > e3_fall_ms["hard"] + 1.5
        and e3_sb_dbc["cosine_5ms"] < e3_sb_dbc["hard"] - 3.0
    )

    return {
        "passed": bool(passed),
        "carrier_hz": carrier_hz,
        "e0_ripple_db": e0_ripple_db,
        "e1_monotonic": monotonic,
        "e1_dyn_range_db": dyn_range_db,
        "e1_ampm_span_deg": ampm_span_deg,
        "e1_amps": e1_amps,
        "e2_swings": e2_swings,
        "e2_retention": e2_retention,
        "e3_fall_ms": e3_fall_ms,
        "e3_sideband_dbc": e3_sb_dbc,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Analyze TX-29 open-loop REG_19 envelope IQ capture.")
    ap.add_argument("iq_npy", help="Path to complex64/complex128 .npy IQ capture")
    ap.add_argument("--fs", type=float, default=64_000.0, help="Sample rate in Hz")
    args = ap.parse_args()
    iq = np.load(args.iq_npy)
    print(json.dumps(analyze_iq(iq, args.fs), indent=2))


if __name__ == "__main__":
    main()
