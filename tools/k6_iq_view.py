"""Verified offline IQ spectrum, waterfall and optional NFM audio preview.

Never opens a serial port, touches RF, accepts a file system path from the
browser, or treats audio as qualified reception. All frequency/time axes are
approximate and based on the capture's reported mean output sample rate.
"""
from __future__ import annotations

import base64
import io
import json
import math
import wave
from pathlib import Path

import numpy as np

from k6_iq_fm_decode import load_verified, demodulate_nfm

WIDTH = 128
MAX_ROWS = 48
FFT_SIZE = 512


def analyze(source: Path, report_file: Path, *, fm: bool = True) -> dict:
    pairs, fs, capture = load_verified(source, report_file)
    iq = pairs[:, 0] + 1j * pairs[:, 1]
    if len(iq) < FFT_SIZE:
        raise ValueError('At least 512 verified IQ samples are required for the spectrum')
    if len(iq) > 1_000_000:
        raise ValueError('IQ capture exceeds the analysis sample limit')
    # A bounded window calculation, not a radio FFT claim or a calibrated
    # dBm measurement. Sweep windows uniformly along *estimated* mean time.
    window = np.hanning(FFT_SIZE)
    nrows = min(MAX_ROWS, max(1, len(iq) // FFT_SIZE))
    starts = np.rint(np.linspace(0, len(iq) - FFT_SIZE, nrows)).astype(np.int64)
    rows = []
    averages = np.zeros(WIDTH, dtype=float)
    for start in starts:
        segment = iq[int(start):int(start) + FFT_SIZE]
        raw = np.abs(np.fft.fftshift(np.fft.fft((segment - segment.mean()) * window)))
        # 128 frequency bins = max of each contiguous group of 4 FFT bins,
        # preserving isolated narrow tones instead of averaging them away.
        linear = raw.reshape(WIDTH, FFT_SIZE // WIDTH).max(axis=1) / (window.sum() * 127.0)
        averages += linear
        rows.append(np.around(np.clip(20 * np.log10(np.maximum(linear, 1e-7)), -120, 0), 1).tolist())
    avg = averages / nrows
    bins = np.around(np.clip(20 * np.log10(np.maximum(avg, 1e-7)), -120, 0), 1)
    frequencies = (np.arange(WIDTH) + .5) / WIDTH * fs - fs / 2
    selected = np.abs(frequencies) > max(50, fs / FFT_SIZE)
    has_peak = bool(np.max(avg[selected]) > 1e-5)
    peak_index = int(np.argmax(np.where(selected, avg, 0))) if has_peak else None
    duration = len(iq) / fs
    out = {
        'kind': 'verified_offline_iq_view', 'qualified_rf': False, 'qualified_audio': False,
        'sample_rate_hz': round(fs, 3), 'duration_s_approx': round(duration, 4),
        'spectrum': bins.tolist(), 'waterfall': rows,
        'frequency_min_hz': round(-fs / 2, 3), 'frequency_max_hz': round(fs / 2, 3),
        'waterfall_row_times_s_approx': np.around((starts + FFT_SIZE / 2) / fs, 4).tolist(),
        'peak_offset_hz_approx': round(float(frequencies[peak_index]), 1) if peak_index is not None else None,
        'axis_note': 'Relative IQ amplitude; no calibrated RF power, frequency, or timing. Time uses average sample rate.',
        'capture_checks': {
            'passed': True,
            'overruns': capture['stats']['overruns'],
            'uncertain': capture['stats']['uncertain'],
            'dma_errors': capture['stats']['dma_errors'],
            'tx_drops': capture['stats']['tx_drops'],
            'missing_samples': capture['continuity']['missing_samples'],
            'frames': capture['stats']['frames'],
            'samples': capture['stats']['outputs'],
            'clips': capture['stats'].get('clips', 0),
            'max_lag': capture['stats'].get('max_lag', 0),
            'mode': capture['stats']['mode'],
            'ratio': capture['stats']['ratio'],
        },
    }
    if fm:
        pcm, diagnostics = demodulate_nfm(iq, fs)
        with io.BytesIO() as audio:
            with wave.open(audio, 'wb') as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(8000)
                wav.writeframes(pcm.tobytes())
            out['audio_wav_base64'] = base64.b64encode(audio.getvalue()).decode('ascii')
        out['fm'] = {
            **diagnostics, 'kind': 'experimental_nfm', 'qualified_audio': False,
            'note': 'Preview only: analog FM noise and GP0/IF distortion are possible; audio is not RF validated.'}
    return out
