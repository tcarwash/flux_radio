"""Bounded, gap-aware PA11 PCM queue and offline Bell 202 consumer.

This is a testable *host-side architecture prototype*, not a continuous
hardware capture driver. The existing PA11 software ADC blocks the MCU
during sampling; inserting this queue does not remove that limitation.

Producer writes numbered, finite chunks; the queue drops the newest
chunk when full rather than modifying unread data. Consumer never joins
audio across missing samples, and never accepts an AX.25 frame without FCS.
SPDX-License-Identifier: MIT
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np

from . import bell202_clock


@dataclass(frozen=True)
class PCMChunk:
    first_sample: int
    samples: np.ndarray


class BoundedChunkRing:
    """Explicit drop-newest queue, with immutable copies and sample indices."""

    def __init__(self, slots: int = 8, max_chunk_samples: int = 256):
        if not 2 <= slots <= 64 or not 32 <= max_chunk_samples <= 1024:
            raise ValueError("invalid bounded PCM queue dimensions")
        self.slots = slots
        self.max_chunk_samples = max_chunk_samples
        self._queue: deque[PCMChunk] = deque()
        self._next_source_sample: int | None = None
        self.source_samples = 0
        self.accepted_samples = 0
        self.dropped_samples = 0
        self.high_water_chunks = 0

    def push(self, first_sample: int, samples: np.ndarray) -> bool:
        values = np.asarray(samples)
        if (values.ndim != 1 or values.dtype.kind not in "ui" or
                not 1 <= len(values) <= self.max_chunk_samples or
                not isinstance(first_sample, (int, np.integer)) or
                first_sample < 0 or first_sample > (1 << 63) - len(values)):
            raise ValueError("invalid PCM chunk or monotonic sample index")
        if (self._next_source_sample is not None and
                first_sample < self._next_source_sample):
            raise ValueError("overlapping or out-of-order PCM chunk")
        self._next_source_sample = first_sample + len(values)
        self.source_samples += len(values)
        if len(self._queue) == self.slots:
            self.dropped_samples += len(values)
            return False
        # The caller can immediately reuse/mutate their source memory.
        chunk = PCMChunk(int(first_sample), values.copy())
        chunk.samples.flags.writeable = False
        self._queue.append(chunk)
        self.accepted_samples += len(values)
        self.high_water_chunks = max(self.high_water_chunks, len(self._queue))
        return True

    def pop(self) -> PCMChunk | None:
        return self._queue.popleft() if self._queue else None

    @property
    def queued_chunks(self) -> int:
        return len(self._queue)


class BoundedAX25Consumer:
    """Windowed receive decoder; resets on missing sample indices.

    Results are CRC-verified. A repeated identical packet at a different
    timestamp is a distinct reception; overlapping decode windows of one
    reception are deduplicated. The buffer and dedup history are bounded.
    """

    def __init__(self, sample_rate_hz: float, *, window_samples: int = 8192,
                 hop_samples: int = 1024):
        fs = float(sample_rate_hz)
        if (not np.isfinite(fs) or not 6000 < fs <= 96000 or
                not 2048 <= window_samples <= 32768 or
                not 64 <= hop_samples <= window_samples // 2 or
                window_samples / fs < .35):
            raise ValueError("invalid bounded decoder window or sample rate")
        self.sample_rate_hz = fs
        self.window_samples = int(window_samples)
        self.hop_samples = int(hop_samples)
        self.buffer = np.empty(0, dtype=np.float64)
        self.buffer_first: int | None = None
        self.expected_sample: int | None = None
        self.missing_samples = 0
        self.resets = 0
        self.windows_decoded = 0
        self.peak_buffer_samples = 0
        self._recent: deque[tuple[bytes, int]] = deque(maxlen=64)

    def _decode_window(self, offset: int, audio: np.ndarray) -> list[dict]:
        result = bell202_clock.decode(audio, self.sample_rate_hz)
        self.windows_decoded += 1
        found = []
        for frame in result["frames"]:
            end_sample = offset + int(round(frame["end_s"] * self.sample_rate_hz))
            # Same bytes within 150 ms are a single reception. The
            # fixed-size history bounds memory even for hostile traffic.
            if any(frame["frame"] == seen and abs(end_sample - end) <
                   .15 * self.sample_rate_hz for seen, end in self._recent):
                continue
            self._recent.append((frame["frame"], end_sample))
            found.append(dict(hex=frame["frame"].hex(),
                              frame=frame["frame"],
                              start_sample=offset+int(round(
                                  frame["start_s"]*self.sample_rate_hz)),
                              end_sample=end_sample,
                              start_s=round((offset/self.sample_rate_hz +
                                             frame["start_s"]), 3),
                              end_s=round(end_sample/self.sample_rate_hz, 3),
                              decoder="adaptive-clock"))
        return found

    def feed(self, chunk: PCMChunk) -> list[dict]:
        first = chunk.first_sample
        values = np.asarray(chunk.samples, dtype=np.float64)
        if (values.ndim != 1 or not len(values) or
                not np.all(np.isfinite(values)) or first < 0):
            raise ValueError("invalid stream consumer input")
        found = []
        if self.expected_sample is not None and first != self.expected_sample:
            if first < self.expected_sample:
                raise ValueError("non-monotonic stream input")
            # Finish any complete pre-gap frame, but NEVER bridge the hole.
            found.extend(self.finish())
            self.missing_samples += first - self.expected_sample
            self.resets += 1
            self.buffer = np.empty(0, dtype=np.float64)
            self.buffer_first = None
        self.expected_sample = first + len(values)
        if self.buffer_first is None:
            self.buffer_first = first
        # Consume long incoming chunks in slices so RAM never grows past
        # window+hop; do not concatenate an unbounded frame.
        for i in range(0, len(values), self.hop_samples):
            self.buffer = np.concatenate((
                self.buffer, values[i:i+self.hop_samples]))
            self.peak_buffer_samples = max(self.peak_buffer_samples,
                                           len(self.buffer))
            while len(self.buffer) >= self.window_samples:
                found.extend(self._decode_window(self.buffer_first,
                                                 self.buffer[:self.window_samples]))
                self.buffer = self.buffer[self.hop_samples:]
                self.buffer_first += self.hop_samples
        return found

    def finish(self) -> list[dict]:
        """Decode a final contiguous short tail; never pad across gaps."""
        found = []
        if (self.buffer_first is not None and
                len(self.buffer) >= .35 * self.sample_rate_hz):
            found = self._decode_window(self.buffer_first, self.buffer)
        return found
