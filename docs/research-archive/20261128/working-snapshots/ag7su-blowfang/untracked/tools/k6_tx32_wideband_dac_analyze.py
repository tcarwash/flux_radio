#!/usr/bin/env python3
"""TX-32 (EXP-B) Wideband Signed DC Frequency DAC offline analyzer.

Supports both:
  1. Synthetic FM complex IQ rendering from Cortex-M0 Unicorn register logs
     (verifying c/k6/mod/tx32_wideband_dac_probe.c, including negative controls:
     FSK DC droop, latched REG_59<9>, or missing REG_51 bias), and
  2. Independent scoring of conducted RTL-SDR complex IQ (.npy) captures.

Zero payload truth is used to calibrate B3's 8-FSK slicer: levels and timing
are fitted solely from the 16-symbol pilot before decoding the 40 held-out
payload symbols (15 bytes) and verifying CRC-16/CCITT-FALSE.

SPDX-License-Identifier: MIT
"""
from __future__ import annotations

import argparse
import json
from typing import Dict, List, Sequence, Tuple

import numpy as np

B2_LEVELS = (0, 16, 32, 48, 64, 80, 96, 112)
M8_GAINS = (8, 24, 40, 56, 72, 88, 104, 120)
PILOT_SYM = (0, 7, 1, 6, 2, 5, 3, 4, 0, 7, 1, 6, 2, 5, 3, 4)
EXPECTED_MSG = b"FLUX-TX32-DAC"


def crc16_ccitt(data: bytes) -> int:
    c = 0xFFFF
    for byte in data:
        c ^= byte << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if (c & 0x8000) else (c << 1) & 0xFFFF
    return c


def synth_iq_from_trace(
    writes: Sequence[Tuple[int, int, float]],
    *,
    fs: float = 48_000.0,
    hz_per_g70: float = 40.0,
    hz_per_g51: float = 40.0,
    droop_tau_ms: float | None = None,
    reg59_inv_live: bool = True,
    tau_lpf_us: float = 120.0,
    snr_db: float = 42.0,
    seed: int = 32,
) -> Tuple[np.ndarray, Dict[str, float]]:
    """Render complex RF IQ from Unicorn fd_write log (reg, value, us)."""
    # Find FSK TX_EN time (REG_59 bit 11).
    tx_en_us = next((t for r, v, t in writes if r == 0x59 and (v & 0x0800)), 0.0)
    t_end_us = max([t for _, _, t in writes] + [tx_en_us + 800_000.0]) + 40_000.0
    n = int(round(t_end_us * 1e-6 * fs))
    dt = 1.0 / fs

    # Track chip modulator registers sample-by-sample.
    fsk_en = False
    fsk_inv = False
    g70 = 0
    sub_en = False
    sub_inv = False
    g51 = 0
    orig_r40 = 0x3516
    r40 = orig_r40
    fsk_start_t = 0.0

    # Group writes by sample index.
    by_idx: Dict[int, List[Tuple[int, int]]] = {}
    for r, v, t_us in writes:
        idx = min(n - 1, max(0, int(round(t_us * 1e-6 * fs))))
        by_idx.setdefault(idx, []).append((r, v))

    df_raw = np.zeros(n, dtype=np.float64)
    for i in range(n):
        if i in by_idx:
            for r, v in by_idx[i]:
                if r == 0x59:
                    new_en = bool(v & 0x0800)
                    if new_en and not fsk_en:
                        fsk_start_t = i * dt
                        fsk_inv = bool(v & 0x0200)
                    elif new_en and reg59_inv_live:
                        fsk_inv = bool(v & 0x0200)
                    fsk_en = new_en
                elif r == 0x70:
                    g70 = (v & 0x7F) if (v & 0x0080) else 0
                elif r == 0x51:
                    sub_en = bool(v & 0x8000)
                    sub_inv = bool(v & 0x2000)
                    g51 = v & 0x7F
                elif r == 0x40:
                    r40 = v

        scale40 = (256.0 + (r40 & 0xFF)) / (256.0 + (orig_r40 & 0xFF))
        f_fsk = 0.0
        if fsk_en:
            sign = -1.0 if fsk_inv else 1.0
            f_fsk = sign * float(g70) * hz_per_g70
            if droop_tau_ms is not None:
                f_fsk *= np.exp(-(i * dt - fsk_start_t) / (droop_tau_ms * 1e-3))
        f_sub = 0.0
        if sub_en:
            f_sub = (-1.0 if sub_inv else 1.0) * float(g51) * hz_per_g51
        df_raw[i] = (f_fsk + f_sub) * scale40

    # Apply wideband PLL/modulator 1-pole LPF.
    alpha = 1.0 - np.exp(-(1e6 * dt) / max(tau_lpf_us, 1.0))
    df = np.empty(n, dtype=np.float64)
    y = 0.0
    for i in range(n):
        y += alpha * (df_raw[i] - y)
        df[i] = y

    phase = 2.0 * np.pi * np.cumsum(df) * dt
    sig = np.exp(1j * phase)
    rng = np.random.default_rng(seed)
    noise_std = 10.0 ** (-snr_db / 20.0) / np.sqrt(2.0)
    iq = (sig + noise_std * (rng.standard_normal(n) + 1j * rng.standard_normal(n))).astype(
        np.complex64
    )
    # B0 starts 25 ms after TX_EN (past 20 ms preamble+sync).
    return iq, {"fs": fs, "b0_start_us": float(tx_en_us + 25_000.0)}


def _fm_demod(iq: np.ndarray, fs: float) -> np.ndarray:
    """Instantaneous frequency in Hz from complex IQ."""
    prod = iq[1:] * np.conj(iq[:-1])
    return np.angle(prod) * (fs / (2.0 * np.pi))


def _unpack_8fsk_symbols(syms: Sequence[int]) -> bytes:
    """Pack 40 x 3-bit symbols (MSB first) into 15 bytes."""
    bits = 0
    for s in syms:
        bits = (bits << 3) | (int(s) & 7)
    return bits.to_bytes(15, "big")


def analyze_iq(
    iq: np.ndarray,
    fs: float,
    *,
    b0_start_us: float,
    write_overhead_ms: float = 0.0,
) -> Dict[str, object]:
    """Independently score B0 (droop), B1 (REG_59<9>), B2 (signed sweep), B3 (8-FSK/chirp/REG_40)."""
    f_hz = _fm_demod(iq, fs)

    def win_med(off_ms: float, dur_ms: float, guard_ms: float = 3.0) -> float:
        a = int(round((b0_start_us * 1e-3 + off_ms + guard_ms) * 1e-3 * fs))
        b = int(round((b0_start_us * 1e-3 + off_ms + dur_ms - guard_ms) * 1e-3 * fs))
        return float(np.median(f_hz[max(0, a) : min(len(f_hz), b)]))

    # B0 (0..120 ms): early vs late DC frequency offset.
    b0_early = win_med(10.0, 40.0, guard_ms=2.0)
    b0_late = win_med(70.0, 40.0, guard_ms=2.0)
    droop_ratio = float(b0_late / b0_early) if abs(b0_early) > 50.0 else 0.0

    # B1 (120..220 ms): 5 x 20 ms REG_59<9> invert slots (+1, -1, +1, -1, +1).
    t_b1 = 120.0
    b1_vals = [win_med(t_b1 + k * (20.0 + write_overhead_ms), 20.0, guard_ms=4.0) for k in range(5)]
    b1_pos = float(np.mean([b1_vals[0], b1_vals[2], b1_vals[4]]))
    b1_neg = float(np.mean([b1_vals[1], b1_vals[3]]))
    reg59_inv_live = (b1_pos > 200.0) and (b1_neg < -200.0) and (b1_pos - b1_neg > 1000.0)

    # B2 (220..380 ms): 8 x 20 ms single-write REG_70 sweep against static -D REG_51.
    t_b2 = t_b1 + 5.0 * (20.0 + write_overhead_ms) + 4.0 * write_overhead_ms
    b2_vals = [win_med(t_b2 + k * (20.0 + write_overhead_ms), 20.0, guard_ms=4.0) for k in range(8)]
    b2_monotonic = all(b2_vals[j + 1] > b2_vals[j] + 150.0 for j in range(7))
    b2_crosses_zero = (b2_vals[0] < -300.0) and (b2_vals[-1] > 300.0)

    # B3a (380..604 ms): 16-sym pilot + 40-sym held-out 8-FSK @ 4 ms/sym.
    sym_ms = 4.0 + write_overhead_ms
    t_b3 = t_b2 + 8.0 * (20.0 + write_overhead_ms)
    pilot_meas = np.array(
        [win_med(t_b3 + k * sym_ms, 4.0, guard_ms=1.0) for k in range(16)], dtype=np.float64
    )
    # Fit linear frequency-vs-symbol law SOLELY from the 16 pilot symbols.
    p_sym = np.array(PILOT_SYM, dtype=np.float64)
    slope, intercept = np.polyfit(p_sym, pilot_meas, 1)

    # Decode 40 held-out payload symbols using frozen pilot fit only.
    payload_meas = np.array(
        [win_med(t_b3 + (16 + k) * sym_ms, 4.0, guard_ms=1.0) for k in range(40)],
        dtype=np.float64,
    )
    est = (payload_meas - intercept) / (slope if abs(slope) > 1.0 else 1.0)
    hard = np.clip(np.rint(est), 0, 7).astype(int)
    decoded_frame = _unpack_8fsk_symbols(hard.tolist())
    msg = decoded_frame[:13]
    rx_crc = (decoded_frame[13] << 8) | decoded_frame[14]
    calc_crc = crc16_ccitt(msg)
    crc_ok = (rx_crc == calc_crc) and (msg == EXPECTED_MSG)

    # B3b (604..668 ms): 32-step linear chirp linearity (R^2).
    t_chirp = t_b3 + 56.0 * sym_ms
    step_c_ms = 2.0 + write_overhead_ms
    chirp_vals = np.array(
        [win_med(t_chirp + k * step_c_ms, 2.0, guard_ms=0.5) for k in range(32)],
        dtype=np.float64,
    )
    x = np.arange(32, dtype=np.float64)
    c_slope, c_int = np.polyfit(x, chirp_vals, 1)
    ss_res = float(np.sum((chirp_vals - (c_slope * x + c_int)) ** 2))
    ss_tot = float(np.sum((chirp_vals - np.mean(chirp_vals)) ** 2))
    chirp_r2 = float(1.0 - ss_res / max(ss_tot, 1e-9))

    # B3c (668..700 ms): REG_40 zoom step vs. full-scale B2[-1] / M8[7].
    t_zoom = t_chirp + 32.0 * step_c_ms + 2.0 * write_overhead_ms
    zoom_hz = win_med(t_zoom, 32.0, guard_ms=5.0)
    full_hz = float(intercept + 7.0 * slope)
    zoom_ratio = float(zoom_hz / full_hz) if abs(full_hz) > 100.0 else 0.0

    passed = (
        droop_ratio >= 0.90
        and b2_monotonic
        and b2_crosses_zero
        and crc_ok
        and chirp_r2 >= 0.98
        and 0.40 <= zoom_ratio <= 0.98
    )

    return {
        "passed": bool(passed),
        "b0_early_hz": b0_early,
        "b0_late_hz": b0_late,
        "b0_droop_ratio": droop_ratio,
        "b1_vals_hz": b1_vals,
        "b1_reg59_inv_live": bool(reg59_inv_live),
        "b2_vals_hz": b2_vals,
        "b2_monotonic": bool(b2_monotonic),
        "b2_crosses_zero": bool(b2_crosses_zero),
        "b3_pilot_slope_hz_per_sym": float(slope),
        "b3_decoded_msg": msg.decode("ascii", errors="replace"),
        "b3_crc_ok": bool(crc_ok),
        "b3_chirp_r2": chirp_r2,
        "b3_zoom_ratio": zoom_ratio,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Analyze TX-32 wideband DC frequency DAC IQ capture.")
    ap.add_argument("iq_npy", help="Path to complex64/complex128 .npy IQ capture")
    ap.add_argument("--fs", type=float, default=48_000.0, help="Sample rate in Hz")
    ap.add_argument("--b0-start-us", type=float, required=True, help="B0 start offset in microseconds")
    args = ap.parse_args()
    iq = np.load(args.iq_npy)
    print(json.dumps(analyze_iq(iq, args.fs, b0_start_us=args.b0_start_us), indent=2))


if __name__ == "__main__":
    main()
