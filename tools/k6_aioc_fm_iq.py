#!/usr/bin/env python3
"""Analyze recorded RTL-SDR IQ from AIOC analog FM tone smoke tests.

Receive-side offline analysis only. Never contacts radio, SDR, PTT or ALSA.
AIOC/SDR captures and manifests should remain on the private workstation.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly, welch

SAMPLE_RATE = 1_024_000
DECIMATION = 16


def read_section(samples, start: float, end: float):
    if not (0 <= start < end <= len(samples) / SAMPLE_RATE):
        raise ValueError("Time window outside capture")
    lo, hi = round(start * SAMPLE_RATE), round(end * SAMPLE_RATE)
    return np.asarray(samples[lo:hi], dtype=np.complex64)


def detected_carrier(samples, t=1.0):
    n = SAMPLE_RATE // 10
    offset = round(t * SAMPLE_RATE)
    x = np.asarray(samples[offset:offset + n])
    if len(x) != n:
        raise ValueError("Carrier sample window outside capture")
    spectrum = abs(np.fft.fft(x * np.hanning(n))) ** 2
    f = np.fft.fftfreq(n, d=1 / SAMPLE_RATE)
    band = np.where((f >= 50_000) & (f <= 180_000))[0]
    maxbin = band[np.argmax(spectrum[band])]
    return float(f[maxbin])


def downconvert(samples, freq_above_center):
    t = np.arange(len(samples), dtype=np.float64) / SAMPLE_RATE
    x = samples * np.exp(-2j * np.pi * freq_above_center * t)
    return resample_poly(x, 1, DECIMATION)


def evaluate(iq: Path, on=(.85, 1.65), off=(3.0, 3.8), expected_tone=1000., carrier_t=1.0):
    if not iq.is_file() or iq.stat().st_size % 8:
        raise ValueError("IQ must be a complete .cf32 (little-endian complex64) file")
    samples = np.memmap(iq, dtype="<c8", mode="r")
    if not 3 * SAMPLE_RATE <= len(samples) <= 20 * SAMPLE_RATE:
        raise ValueError("Expected bounded 3..20 s at 1024000 sps")
    freq = detected_carrier(samples, carrier_t)
    on_rf = downconvert(read_section(samples, *on), freq)
    off_rf = downconvert(read_section(samples, *off), freq)
    p_on = float(np.mean(abs(on_rf) ** 2))
    p_off = float(np.mean(abs(off_rf) ** 2))
    on_off = 10 * math.log10(p_on / max(p_off, 1e-20))
    low_rate = SAMPLE_RATE / DECIMATION
    deviation = np.angle(on_rf[1:] * on_rf[:-1].conj()) * low_rate / (2 * math.pi)
    deviation -= deviation.mean()
    t = np.arange(len(deviation)) / low_rate
    component = 2 * np.mean(deviation * np.exp(-2j * np.pi * expected_tone * t))
    freqs, psd = welch(deviation, fs=low_rate, nperseg=16384, noverlap=8192)
    peak = np.flatnonzero(abs(freqs - expected_tone) <= 30)
    best = peak[np.argmax(psd[peak])]
    exclude = ((freqs >= 200) & (freqs <= 3500) &
               (abs(freqs - expected_tone) > 100))
    noise = float(np.median(psd[exclude]))
    tone_snr = 10 * math.log10(float(psd[best]) / max(noise, 1e-24))
    near_rail = np.mean((abs(read_section(samples,*on).real) > .98) |
                        (abs(read_section(samples,*on).imag) > .98))
    return {
        "iq": str(iq),
        "format": "complex64 LE 1024000 sps",
        "duration_s": round(len(samples)/SAMPLE_RATE,3),
        "analysis_only": True,
        "on_window_s": list(on),
        "off_window_s": list(off),
        "carrier_offset_from_sdr_center_hz": round(freq, 1),
        "rf_on_off_power_db": round(on_off,2),
        "injected_tone_hz": expected_tone,
        "demodulated_peak_hz": round(float(freqs[best]), 2),
        "demodulated_tone_noise_psd_db": round(tone_snr, 2),
        "coherent_tone_deviation_peak_hz": round(abs(component), 2),
        "frequency_deviation_rms_hz": round(float(np.std(deviation)), 2),
        "near_adc_rail_pct": round(float(100*near_rail),4),
        "rf_carrier_visible": on_off > 12,
        "modulation_tone_visible": bool(tone_snr > 12 and abs(freqs[best]-expected_tone)<20)
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--iq", type=Path, required=True)
    p.add_argument("--tone-hz", type=float, default=1000)
    p.add_argument("--on", nargs=2, type=float, default=(.85, 1.65))
    p.add_argument("--off", nargs=2, type=float, default=(3.0, 3.8))
    p.add_argument("--json-out", type=Path)
    a = p.parse_args()
    if not 250 <= a.tone_hz <= 2500:
        p.error("tone must be 250..2500Hz")
    result = evaluate(a.iq,tuple(a.on),tuple(a.off),a.tone_hz)
    print(json.dumps(result, indent=2))
    if a.json_out:
        if a.json_out.exists():
            p.error(f"Refusing to overwrite {a.json_out}")
        a.json_out.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
