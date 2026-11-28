#!/usr/bin/env python3
"""Offline experimental NFM discriminator for verified Flux serial IQ captures.

No hardware/serial use. Input: .npz and matching .json produced by
k6_iq_capture.py. Output: a WAV and derived diagnostics (not RF qualification).
"""
from __future__ import annotations

import argparse
import json
import math
import struct
import wave
import zipfile
from pathlib import Path

import numpy as np

CAPTURE_LIMIT = 8 * 1024 * 1024
CONTINUITY_KEYS = ('sequence_gaps', 'index_gaps', 'nonmonotonic_timestamps',
                   'frame_count_mismatch', 'missing_samples')
FAULT_KEYS = ('overruns', 'uncertain', 'tx_drops', 'dma_errors')


def load_verified(npz_path: Path, report_path: Path):
    """Refuse untrusted/partial IQ, no timestamp reconstruction across gaps."""
    report = json.loads(report_path.read_text())
    if not isinstance(report, dict) or report.get('passed') is not True:
        raise ValueError('capture not verified as passed; refusing to fill IQ gaps')
    stats, gaps = report.get('stats'), report.get('continuity')
    if not isinstance(stats, dict) or not isinstance(gaps, dict):
        raise ValueError('capture is missing statistics or continuity evidence')
    if any(type(gaps.get(k)) is not int or gaps[k] != 0 for k in CONTINUITY_KEYS):
        raise ValueError('capture has missing/invalid continuity counters')
    if any(type(stats.get(k)) is not int or stats[k] != 0 for k in FAULT_KEYS):
        raise ValueError('capture has DMA/UART/drop faults')
    if stats.get('status') != 0 or stats.get('mode') not in (1,2):
        raise ValueError('capture must be a successful complex IQ mode')
    fs = report.get('output_samples_per_second')
    if not isinstance(fs, (float,int)) or not math.isfinite(fs) or not 6000 <= fs <= 100000:
        raise ValueError('capture lacks a credible measured sample rate')
    if not isinstance(stats.get('outputs'),int) or not 3 <= stats['outputs'] <= 1000000:
        raise ValueError('capture sample count invalid')
    if npz_path.stat().st_size > CAPTURE_LIMIT:
        raise ValueError('capture archive exceeds limit')
    with zipfile.ZipFile(npz_path) as archive:
        files = archive.infolist()
        if len(files) != 2 or any(f.file_size > CAPTURE_LIMIT for f in files) or sum(f.file_size for f in files) > CAPTURE_LIMIT:
            raise ValueError('capture archive has unexpected members or expanded size')
    with np.load(npz_path, allow_pickle=False) as data:
        if set(data.files) != {'samples','frames'}:
            raise ValueError('expected samples and frames in IQ capture')
        samples = data['samples']
        frames = data['frames']
    if samples.ndim != 1 or samples.dtype != np.int8 or len(samples) != stats['outputs'] * 2:
        raise ValueError('IQ sample format or count mismatch')
    if (frames.ndim != 2 or frames.shape[1] != 7 or frames.dtype != np.uint32
            or len(frames) != stats.get('frames') or not len(frames)):
        raise ValueError('IQ frame index metadata mismatch')
    if int(frames[:,4].astype(np.uint64).sum()) != stats['outputs']:
        raise ValueError('frame metadata does not account for samples')
    if not np.all(frames[:,5] == stats['mode']) or not np.all(frames[:,6] == stats['ratio']):
        raise ValueError('frame mode/decimation changed during capture')
    if int(frames[0,0]) != 0 or not np.array_equal(frames[:,0], np.arange(len(frames), dtype=np.uint32)):
        raise ValueError('non-contiguous frame sequences')
    if np.any(np.diff(frames[:,2].astype(np.int64)) <= 0):
        raise ValueError('non-monotonic frame timestamps')
    strides = frames[:-1,4].astype(np.uint64) * (64 * stats['ratio'])
    if len(strides) and not np.array_equal(np.diff(frames[:,1].astype(np.int64)), strides.astype(np.int64)):
        raise ValueError('non-contiguous source indices')
    return samples.reshape(-1,2).astype(np.float64).view(), float(fs), report


def lowpass(x: np.ndarray, fs: float, cutoff: float):
    taps = 81
    t = np.arange(taps, dtype=float) - (taps - 1) / 2
    filt = 2 * cutoff / fs * np.sinc(2 * cutoff / fs * t) * np.hamming(taps)
    filt /= filt.sum()
    return np.convolve(x, filt, mode='same')


def demodulate_nfm(iq: np.ndarray, sample_rate: float, *, deviation_hz=2500.0,
                   audio_rate=8000, deemphasis_us=75.0):
    """Return signed mono PCM16 and diagnostic statistics from complex IQ.

    Experimental FM discriminator, not an IF/frequency calibrator. Assumes
    a single FM signal already centered within the IQ passband, and that the
    actual deviation does not exceed the sample rate's unaliased range.
    """
    z = np.asarray(iq)
    if z.ndim != 1 or len(z) < 128 or not np.iscomplexobj(z) or not np.all(np.isfinite(z)):
        raise ValueError('at least 128 finite complex IQ samples are required')
    if not (6000 <= sample_rate <= 100000 and 8000 <= audio_rate <= 48000
            and 0 < deviation_hz < sample_rate/2 and 0 <= deemphasis_us <= 500):
        raise ValueError('invalid measured rate, deviation or audio filter')
    amplitude = np.abs(z)
    median_amplitude = float(np.median(amplitude))
    if not median_amplitude > 0:
        raise ValueError('IQ has no measurable amplitude')
    # Phase difference of adjacent complex samples: radians -> hertz.
    phi = np.angle(z[1:] * np.conj(z[:-1]))
    frequency = phi * (sample_rate / (2 * math.pi))
    # A global median removes the carrier/mixer offset, not arbitrary RF drift.
    carrier_offset_hz = float(np.median(frequency))
    discriminator = frequency - carrier_offset_hz
    # Do not infer RF signal presence from a quiet/zero-magnitude IF interval.
    weak = (amplitude[1:] < median_amplitude * 0.05) | (amplitude[:-1] < median_amplitude * 0.05)
    discriminator[weak] = 0.0
    cutoff = min(3000.0, sample_rate * .35)
    audio = lowpass(discriminator, sample_rate, cutoff)
    if deemphasis_us:
        alpha = -math.expm1(-1.0 / (sample_rate * deemphasis_us * 1e-6))
        acc = 0.0
        for i, v in enumerate(audio):
            acc += alpha * (v - acc)
            audio[i] = acc
    duration = len(audio)/sample_rate
    count = int(round(duration * audio_rate))
    if count <= 0 or count > 80000:
        raise ValueError('demodulated duration exceeds bounded capture length')
    times = np.arange(count, dtype=np.float64) / audio_rate
    resampled = np.interp(times, np.arange(len(audio))/sample_rate, audio,
                          left=0, right=0)
    pcm = np.rint(np.clip(resampled / deviation_hz, -1, 1) * 30000).astype('<i2')
    return pcm, dict(measured_iq_rate_hz=sample_rate, audio_rate_hz=audio_rate,
                     duration_s=duration, center_offset_hz=carrier_offset_hz,
                     deviation_reference_hz=deviation_hz, audio_lowpass_hz=cutoff,
                     deemphasis_us=deemphasis_us,
                     weak_iq_pairs=int(weak.sum()),
                     clipping_fraction=float(np.mean(np.abs(resampled)>deviation_hz)))


def process(source: Path, report_file: Path, output: Path, *, deviation_hz=2500.,
            deemphasis_us=75.):
    if output.suffix.lower() != '.wav' or output.resolve() in (source.resolve(),report_file.resolve()):
        raise ValueError('output must be a distinct .wav file')
    if output.exists() or output.with_suffix('.fm.json').exists():
        raise FileExistsError('output or FM report already exists; refusing overwrite')
    sample_pairs, fs, report = load_verified(source, report_file)
    iq = sample_pairs[:,0] + 1j*sample_pairs[:,1]
    pcm, diagnostic = demodulate_nfm(iq, fs, deviation_hz=deviation_hz,
                                      deemphasis_us=deemphasis_us)
    diagnostic.update(kind='experimental_offline_nfm', qualified_audio=False,
                      original_capture_passed=True, source_npz=source.name,
                      note='IQ is software-derived, non-calibrated; audio fidelity and RF content unverified.')
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('xb') as raw:
        with wave.open(raw, 'wb') as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(8000)
            wav.writeframes(pcm.tobytes())
    try:
        with output.with_suffix('.fm.json').open('x') as f:
            json.dump(diagnostic, f, indent=2)
            f.write('\n')
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return diagnostic


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture', type=Path, help='verified serial IQ .npz')
    parser.add_argument('--report', type=Path, help='matching capture .json (default: same stem)')
    parser.add_argument('--output', type=Path, required=True, help='new .wav path (will not overwrite)')
    parser.add_argument('--deviation-hz', type=float, default=2500., help='normalization reference, not measured RF deviation')
    parser.add_argument('--deemphasis-us', type=float, default=75., help='FM de-emphasis time constant (0 disables)')
    args = parser.parse_args()
    result = process(args.capture, args.report or args.capture.with_suffix('.json'),
                     args.output, deviation_hz=args.deviation_hz,
                     deemphasis_us=args.deemphasis_us)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
