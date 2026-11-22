"""Bounded offline Bell 202 symbol-clock acquisition and transition tracking.

This is a host-side experimental receiver, NOT a K6 firmware/streaming
implementation. It acquires timing only from repeated HDLC opening flags,
then tracks mark/space transitions through the AX.25 body. Valid FCS is
required for every returned frame; flags alone are never a decode.

For the PA11 bench the RF trigger is expected to catch the opening flags
in roughly the first 220 ms. Missing that preamble is allowed to return
zero frames, not a guessed identity.
SPDX-License-Identifier: MIT
"""
from __future__ import annotations

import numpy as np
from scipy import signal

from . import aprs


FLAG = np.array((0, 1, 1, 1, 1, 1, 1, 0), dtype=np.int8)
BAUD_CANDIDATES = range(1190, 1211)
ACQUISITION_SECONDS = 0.22
MIN_FLAGS = 6
MAX_CLOCK_CANDIDATES = 8


def tone_soft(audio: np.ndarray, sample_rate_hz: float) -> np.ndarray:
    """Return normalized, *uncalibrated* Bell 202 mark-minus-space energy."""
    fs = float(sample_rate_hz)
    x = signal.detrend(np.asarray(audio, dtype=np.float64))
    times = np.arange(len(x), dtype=np.float64) / fs
    width = max(5, int(round(fs / aprs.BAUD)))
    window = np.ones(width) / width
    energy = []
    for hz in (aprs.MARK, aprs.SPACE):
        shifted = x * np.exp(-2j * np.pi * hz * times)
        envelope = signal.fftconvolve(shifted, window, mode="same")
        energy.append(np.abs(envelope)**2)
    return (energy[0]-energy[1])/(energy[0]+energy[1]+1e-12)


def acquire(soft: np.ndarray, fs: float) -> list[tuple[int, float, int]]:
    """Return (opening flag count, initial bit period in baud, phase in samples).

    Candidate selection uses HDLC flags in the opening 220 ms, not the
    transmitted packet, its callsign or its payload. This acquisition
    intentionally does not assert that a frame has been received.
    """
    end = min(len(soft), int(fs * ACQUISITION_SECONDS))
    if end < int(fs * 0.06):
        return []
    found = []
    for baud in BAUD_CANDIDATES:
        samples_per_bit = fs / baud
        for phase in np.arange(0, samples_per_bit, 0.5):
            indices = (phase+np.arange(int((end-phase)/samples_per_bit)) *
                       samples_per_bit).astype(np.int64)
            if len(indices) < 12:
                continue
            tone = (soft[indices] > 0).astype(np.int8)
            nrzi = (tone[1:] == tone[:-1]).astype(np.int8)
            count = int(np.sum(np.all(
                np.lib.stride_tricks.sliding_window_view(nrzi, 8) == FLAG,
                axis=1)))
            if count >= MIN_FLAGS:
                # Stronger flag evidence first. Prefer nominal clock for
                # equal counts, not a byte string known in advance.
                found.append((count, baud, float(phase)))
    return sorted(found, key=lambda c: (-c[0], abs(c[1]-aprs.BAUD),
                                       abs(c[2])))[:MAX_CLOCK_CANDIDATES]


def _track(soft: np.ndarray, fs: float, baud: int, phase: float):
    """Recover symbols; make bounded phase/rate corrections at tone edges."""
    period = fs / baud
    center = phase
    tones: list[int] = []
    centers: list[float] = []
    adjustments = 0
    while center < len(soft):
        sample = int(round(center))
        if sample >= len(soft):
            break
        bit = int(soft[sample] > 0)
        tones.append(bit)
        centers.append(center)
        if len(tones) > 1 and bit != tones[-2]:
            # The latest true tone transition lies midway between the
            # preceding and current symbol centers. Search no farther
            # than 35% of one bit; reject unobserved transitions.
            expected = center - period / 2
            first = max(0, int(expected - .35*period))
            last = min(len(soft)-1, int(expected + .35*period))
            vicinity = soft[first:last+1]
            edges = np.flatnonzero(np.signbit(vicinity[1:]) !=
                                   np.signbit(vicinity[:-1]))
            if edges.size:
                actual = first + edges[np.argmin(
                    np.abs((first+edges+.5)-expected))] + .5
                error = float(np.clip(actual-expected,
                                      -.35*period, .35*period))
                # PI-like bounded tracking: a short phase correction
                # and a much slower drift correction. Rate is held
                # within +/- 2.5% regardless of input noise.
                center += .10*error
                period = float(np.clip(period + .0003*error,
                                       fs/1230, fs/1170))
                adjustments += 1
        center += period
    return np.asarray(tones, dtype=np.int8), centers, adjustments, fs/period


def decode(audio: np.ndarray, sample_rate_hz: float) -> dict:
    """Decode CRC-valid AX.25 frames with acquired and tracked clock.

    Returns a diagnostic dictionary; frames include raw bytes, timestamps,
    and uncalibrated clock diagnostics. Noise and unmatched flags yield an
    empty frames list. Input audio is neither mutated nor normalized WAV.
    """
    x = np.asarray(audio)
    fs = float(sample_rate_hz)
    if (not np.isfinite(fs) or not 6000 < fs <= 96000 or
            x.ndim != 1 or not np.isrealobj(x) or
            not np.issubdtype(x.dtype, np.number) or
            len(x) < int(fs*.25) or not np.all(np.isfinite(x))):
        raise ValueError("invalid finite Bell 202 recording or sample rate")
    soft = tone_soft(x, fs)
    candidates = acquire(soft, fs)
    decoded: dict[bytes, dict] = {}
    for flags, baud, phase in candidates:
        tones, centers, adjustments, effective_baud = _track(soft, fs, baud, phase)
        for first, last, valid, frame in aprs.hdlc_spans(tones):
            if not valid:
                continue
            decoded.setdefault(frame, dict(
                frame=frame, start_s=round(centers[first]/fs, 3),
                end_s=round(centers[min(last-1, len(centers)-1)]/fs, 3),
                acquisition_baud=baud, final_clock_baud=round(effective_baud, 2),
                acquisition_flags=flags, clock_adjustments=adjustments))
    return dict(max_acquisition_flags=max((p[0] for p in candidates), default=0),
                candidates_tested=len(candidates),
                frames=list(decoded.values()))
