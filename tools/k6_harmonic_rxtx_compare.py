#!/usr/bin/env python3
"""Offline compare bounded SDR IQ before/during/after one known TX pulse.

Supports fundamental-referenced *harmonic candidates*, not RF power or
certification. Independent receiver gain, antenna response, nonlinear
front end, and oscillator accuracy are unknown. Nothing here opens a radio.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


def analyze(iq_path: Path, meta_path: Path, tx_path: Path,
            *, harmonic: int, observed_fundamental_hz: float) -> dict:
    if harmonic not in (2, 3):
        raise ValueError('harmonic must be 2 or 3')
    meta = json.loads(meta_path.read_text())
    tx = json.loads(tx_path.read_text())
    fs = meta['fs']
    if fs != 1024000 or not tx.get('tx_success'):
        raise ValueError('expected 1.024 MSPS verified TX run')
    with iq_path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    if digest != meta['sha256']:
        raise ValueError('capture hash mismatch')
    expected = harmonic * meta['nominal_tx_hz']
    if meta['expected_harmonic_hz'] != expected:
        raise ValueError('wrong expected harmonic')
    target = harmonic * observed_fundamental_hz
    if not abs(target - expected) < 150000:
        raise ValueError('observed reference outside allowed receiver calibration')
    nfft = 32768
    step = fs // 10
    window = np.hanning(nfft)
    frequency = np.fft.fftfreq(nfft, 1 / fs) + meta['center_hz']
    band = np.flatnonzero(np.abs(frequency - target) < 12000)
    if len(band) < 100:
        raise ValueError('target outside captured RF bandwidth')
    data = np.memmap(iq_path, mode='r', dtype=np.uint8)
    t0 = meta['start_epoch']
    tx0 = tx['ptt_start_epoch']
    if not t0 < tx0 < tx['ptt_end_epoch'] < meta['end_epoch']:
        raise ValueError('TX outside receiver window')
    if len(data) != meta['sample_bytes']:
        raise ValueError('unexpected I/Q length')

    def psd(relative_s: float) -> np.ndarray:
        i = int((tx0 + relative_s - t0) * fs)
        if i < 0 or i + step >= len(data)//2:
            raise ValueError('requested window outside I/Q capture')
        buf = data[2*i:2*(i+step)]
        iq = (buf[::2].astype(np.float32) - 127.5
              + 1j * (buf[1::2].astype(np.float32) - 127.5))
        accum = np.zeros(nfft, dtype=np.float64)
        k = step // nfft
        for j in range(k):
            v = np.fft.fft(iq[j*nfft:(j+1)*nfft]*window)
            accum += (v.real*v.real + v.imag*v.imag)
        return accum/k

    off = [psd(float(x)) for x in np.arange(-3.0, -1.0, .1)]
    off += [psd(float(x)) for x in np.arange(1.4, 3.4, .1)]
    on_offsets = np.arange(.10, .31, .05)
    on = [psd(float(x)) for x in on_offsets]
    reference = np.median(off, axis=0)
    signal = np.mean(on, axis=0)
    ratio = (signal + 1e-6)/(reference + 1e-6)
    idx = band[np.argmax(ratio[band])]
    center = float(frequency[idx])
    one_khz = np.flatnonzero(np.abs(frequency-center) <= 500)
    windows = []
    for dt, spectrum in zip(on_offsets, on):
        power_db = 10*np.log10(
            np.max((spectrum[one_khz] + 1e-6)/(reference[one_khz] + 1e-6)))
        windows.append(dict(relative_s=round(float(dt), 3),
                            gain_over_off_db=round(float(power_db), 2)))
    false_positive = []
    for spectrum in off:
        false_positive.append(10*np.log10(np.max(
            (spectrum[one_khz]+1e-6)/(reference[one_khz]+1e-6))))
    confidence = (10*np.log10(ratio[idx]) >= 10
                  and sum(x['gain_over_off_db'] >= 10 for x in windows) >= 3
                  and np.quantile(false_positive, .95) < 10)
    return {
      'analysis': 'fundamental-referenced narrowband RX candidate, not radiated TX power',
      'harmonic': harmonic,
      'nominal_hz': expected,
      'observed_fundamental_reference_hz': observed_fundamental_hz,
      'candidate_hz': round(center, 2),
      'candidate_minus_reference_hz': round(center-target, 2),
      'receiver_center_hz': meta['center_hz'],
      'receiver_gain_tenth_db': meta.get('measured_tuner_gain_tenth_db',
                                         meta['gain_tenth_db']),
      'tx_start_epoch': tx0,
      'tx_end_epoch': tx['ptt_end_epoch'],
      'candidate_on_off_db': round(float(10*np.log10(ratio[idx])), 2),
      'candidate_on_windows': windows,
      'background_95pct_db': round(float(np.quantile(false_positive, .95)), 2),
      'rf_correlated_candidate': bool(confidence),
      'claim_of_transmitter_harmonic': False,
      'capture_sha256': digest,
      'caveat': 'RF front-end-generated harmonics remain possible; no calibrated dBc, masks, or absolute power'
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--iq', required=True, type=Path)
    p.add_argument('--meta', required=True, type=Path)
    p.add_argument('--tx', required=True, type=Path)
    p.add_argument('--harmonic', required=True, type=int, choices=(2, 3))
    p.add_argument('--observed-fundamental-hz', required=True, type=float)
    p.add_argument('--out', type=Path)
    a = p.parse_args(argv)
    result = analyze(a.iq, a.meta, a.tx,
                     harmonic=a.harmonic,
                     observed_fundamental_hz=a.observed_fundamental_hz)
    if a.out:
        with a.out.open('x') as f:
            json.dump(result, f, indent=2)
            f.write('\n')
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
