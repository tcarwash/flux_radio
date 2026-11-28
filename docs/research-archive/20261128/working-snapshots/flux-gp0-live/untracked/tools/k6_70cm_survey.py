#!/usr/bin/env python3
"""Receive-only, relative 70-cm simplex occupancy survey with RTL2832U.

Does not operate or retune the K6, and never transmits. Quiet readings are
not proof of a vacant channel, calibrated signal power or RF test clearance.
"""
import argparse
import ctypes as ct
import json
import math
from pathlib import Path
import time

import numpy as np

RATE = 1_024_000
CENTER_HZ = 446_200_000  # Keep RTL DC spur away from candidate simplex channels.
CANDIDATES_HZ = (446_075_000, 446_125_000, 446_150_000, 446_175_000)
CALLING_HZ = 446_000_000
FFT_N = 4096


def spectrum(raw):
    """Mean raw-IQ periodogram (relative only), frequency bins in Hertz."""
    iq = np.frombuffer(raw, dtype=np.uint8)
    if len(iq) % 2:
        raise ValueError('IQ buffer must contain complete I/Q pairs')
    samples = (iq[0::2].astype(np.float32) - 127.5 +
               1j * (iq[1::2].astype(np.float32) - 127.5))
    frames = len(samples) // FFT_N
    if frames < 2:
        raise ValueError('Insufficient IQ samples')
    window = np.hanning(FFT_N)
    x = samples[:frames * FFT_N].reshape(frames, FFT_N) * window
    power = np.mean(np.abs(np.fft.fftshift(np.fft.fft(x, axis=1), axes=1)) ** 2,
                    axis=0)
    return np.fft.fftshift(np.fft.fftfreq(FFT_N, d=1 / RATE)) + CENTER_HZ, power


def metrics(freqs, power):
    """Channel power versus nearby flanks; not a spectral vacancy decision."""
    out = {}
    for hz in CANDIDATES_HZ:
        delta = np.abs(freqs - hz)
        inside = power[delta <= 9_000]
        flanks = power[(delta >= 30_000) & (delta <= 65_000)]
        if len(inside) < 3 or len(flanks) < 3:
            raise ValueError('Requested channel outside useful survey span')
        ratio = float(np.mean(inside) / max(float(np.median(flanks)), 1e-15))
        out[f'{hz / 1e6:.3f}'] = round(10 * math.log10(max(ratio, 1e-15)), 2)
    return out


class RTLReceiver:
    def __enter__(self):
        self.lib = ct.CDLL('librtlsdr.so.0')
        self.lib.rtlsdr_open.argtypes = (ct.POINTER(ct.c_void_p), ct.c_uint32)
        self.lib.rtlsdr_close.argtypes = (ct.c_void_p,)
        self.lib.rtlsdr_set_sample_rate.argtypes = (ct.c_void_p, ct.c_uint32)
        self.lib.rtlsdr_set_center_freq.argtypes = (ct.c_void_p, ct.c_uint32)
        self.lib.rtlsdr_set_tuner_gain_mode.argtypes = (ct.c_void_p, ct.c_int)
        self.lib.rtlsdr_reset_buffer.argtypes = (ct.c_void_p,)
        self.lib.rtlsdr_read_sync.argtypes = (ct.c_void_p, ct.c_void_p, ct.c_int, ct.POINTER(ct.c_int))
        self.handle = ct.c_void_p()
        if self.lib.rtlsdr_open(ct.byref(self.handle), 0) != 0:
            raise RuntimeError('Could not open RTL-SDR receiver; ensure it is not in use')
        try:
            for func, arg in ((self.lib.rtlsdr_set_sample_rate, RATE),
                              (self.lib.rtlsdr_set_center_freq, CENTER_HZ),
                              (self.lib.rtlsdr_set_tuner_gain_mode, 0)):
                if func(self.handle, arg) != 0:
                    raise RuntimeError('Could not configure RTL-SDR')
            if self.lib.rtlsdr_reset_buffer(self.handle) != 0:
                raise RuntimeError('Could not reset RTL-SDR read buffer')
        except Exception:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *_):
        if self.handle:
            self.lib.rtlsdr_close(self.handle)
            self.handle = None

    def capture(self, complex_samples=131_072):
        buf = ct.create_string_buffer(2 * complex_samples)
        n = ct.c_int()
        rc = self.lib.rtlsdr_read_sync(self.handle, buf, len(buf), ct.byref(n))
        if rc != 0 or n.value != len(buf):
            raise RuntimeError(f'RTL-SDR read failed (rc={rc}, bytes={n.value})')
        return buf.raw


def survey(intervals, gap_seconds=0.0):
    scans = []
    timestamps = []
    with RTLReceiver() as dev:
        for i in range(intervals):
            frequencies, power = spectrum(dev.capture())
            timestamps.append(time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
            scans.append(metrics(frequencies, power))
            if gap_seconds and i + 1 < intervals:
                time.sleep(gap_seconds)
    per_channel = {name: {
        'median_over_scans_db': round(float(np.median([s[name] for s in scans])), 2),
        'max_over_scans_db': round(max(s[name] for s in scans), 2),
    } for name in scans[0]}
    return {
        'mode': 'RTL-SDR receive only; K6 not operated',
        'center_hz': CENTER_HZ, 'sample_rate_hz': RATE,
        'capture_intervals': intervals, 'gap_seconds': gap_seconds,
        'capture_timestamps_utc': timestamps,
        'channel_width_evaluated_hz': 18_000,
        'calling_frequency_excluded_hz': CALLING_HZ,
        'candidate_frequency_mhz': [hz / 1e6 for hz in CANDIDATES_HZ],
        'relative_channel_energy_db': per_channel,
        'samples': scans,
        'limitations': [
            'No channel is declared unused from a short RTL-SDR survey.',
            'No calibration of RF power, antenna, line loss or local interference sources.',
            'Local regional band-plan and repeater input checks remain necessary.',
            'No K6 transmission until dummy load, RF isolation and operator bench gates are verified.',
        ],
        'tx_authorized_by_survey': False,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--intervals', type=int, default=16, help='0.128 s IQ snapshots (default 16)')
    p.add_argument('--gap', type=float, default=0.0, help='Seconds between observations (default 0)')
    p.add_argument('--json', type=Path, help='Save a new JSON report; refuse overwrite')
    args = p.parse_args(argv)
    if not 1 <= args.intervals <= 200:
        p.error('--intervals must be in 1..200')
    if not 0 <= args.gap <= 10 or not math.isfinite(args.gap):
        p.error('--gap must be a finite number in 0..10')
    result = survey(args.intervals, args.gap)
    result['captured_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    if args.json:
        with args.json.open('x', encoding='utf-8') as f:
            json.dump(result, f, indent=2)
            f.write('\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
