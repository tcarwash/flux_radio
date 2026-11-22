"""No-hardware bounded PCM ring and gap-aware decoding regression tests."""
from __future__ import annotations

import numpy as np
import pytest

from modem import aprs
from modem.pa11_stream import PCMChunk, BoundedChunkRing, BoundedAX25Consumer


def packet_samples() -> tuple[np.ndarray, bytes]:
    frame = aprs.frame("N0CALL-1", "APRS", ">Buffered PA11 decoder test")
    audio, _ = aprs.packet_audio([frame], fs=8000, pre_flags=24)
    raw = np.rint(np.clip(170 + 55*audio, 0, 253)).astype(np.uint8)
    raw = np.pad(raw, (200, 8192-len(raw)-200), constant_values=170)
    return raw, frame


def consume_chunks(samples, *, start=0, queued_slots=8, drain_every=4):
    ring = BoundedChunkRing(queued_slots, max_chunk_samples=128)
    decoder = BoundedAX25Consumer(8000, window_samples=8192, hop_samples=1024)
    found = []

    def drain():
        while (chunk := ring.pop()) is not None:
            found.extend(decoder.feed(chunk))
    for i in range(0, len(samples), 128):
        assert ring.push(start+i, samples[i:i+128])
        if (i//128+1) % drain_every == 0:
            drain()
    drain()
    found.extend(decoder.finish())
    return found, decoder, ring


def test_chunked_full_packet_round_trip_and_memory_bounds():
    raw, frame = packet_samples()
    found, decoder, ring = consume_chunks(raw)
    assert [hit["frame"] for hit in found] == [frame]
    assert found[0]["start_sample"] < found[0]["end_sample"]
    assert found[0]["decoder"] == "adaptive-clock"
    assert ring.dropped_samples == 0
    assert ring.queued_chunks == 0
    assert ring.high_water_chunks <= 4
    assert decoder.resets == decoder.missing_samples == 0
    assert decoder.peak_buffer_samples <= 8192+1024


def test_buffered_audio_stays_indexed_at_nonzero_offset():
    raw, frame = packet_samples()
    found, decoder, _ = consume_chunks(raw, start=30000)
    assert len(found) == 1
    assert found[0]["frame"] == frame
    assert 30000 < found[0]["start_sample"] < found[0]["end_sample"] < 38192
    assert found[0]["start_s"] > 30000/8000


def test_dropped_chunks_are_visible_and_never_rejoined():
    raw, frame = packet_samples()
    ring = BoundedChunkRing(slots=3, max_chunk_samples=128)
    receiver = BoundedAX25Consumer(8000)
    # Before the frame, intentionally overflow the queue once.
    for at in (0, 128, 256):
        assert ring.push(at, raw[at:at+128])
    assert not ring.push(384, raw[384:512])
    assert ring.dropped_samples == 128
    assert ring.source_samples == 512
    collected = []
    while (chunk := ring.pop()) is not None:
        collected.extend(receiver.feed(chunk))
    # A later block is correctly indexed and makes the gap explicit.
    assert ring.push(512, raw[512:640])
    collected.extend(receiver.feed(ring.pop()))
    assert receiver.resets == 1
    assert receiver.missing_samples == 128
    # Introduce a gap *inside* the real frame. No portion before it can
    # be silently welded to a later portion to create a CRC-valid packet.
    receiver = BoundedAX25Consumer(8000)
    collected = []
    for i in range(0, 8192, 128):
        if 2560 <= i < 3072:
            continue
        collected.extend(receiver.feed(PCMChunk(i, raw[i:i+128])))
    collected.extend(receiver.finish())
    assert collected == []
    assert receiver.missing_samples == 512
    assert receiver.resets == 1
    assert receiver.peak_buffer_samples <= receiver.window_samples + receiver.hop_samples


def test_repeated_identical_packets_at_new_times_are_not_suppressed():
    raw, frame = packet_samples()
    found, receiver, ring = consume_chunks(
        np.concatenate((raw, raw)), drain_every=2)
    matches = [x for x in found if x["frame"] == frame]
    assert len(matches) == 2
    assert matches[1]["start_sample"] - matches[0]["start_sample"] == 8192
    assert ring.dropped_samples == 0


def test_ring_owns_samples_and_rejects_reordered_inputs():
    ring = BoundedChunkRing(slots=2, max_chunk_samples=64)
    buf = np.array([5]*64, dtype=np.uint8)
    assert ring.push(0, buf)
    buf[:] = 0
    first = ring.pop()
    assert first.samples.tolist() == [5]*64
    assert not first.samples.flags.writeable
    with pytest.raises(ValueError, match="overlapping"):
        ring.push(32, buf)
    with pytest.raises(ValueError):
        ring.push(64, buf.astype(float))
    assert ring.push(64, buf)


def test_queue_is_bounded_and_drop_newest_preserves_oldest():
    ring = BoundedChunkRing(slots=2, max_chunk_samples=64)
    assert ring.push(0, np.full(64, 1, dtype=np.uint8))
    assert ring.push(64, np.full(64, 2, dtype=np.uint8))
    assert not ring.push(128, np.full(64, 3, dtype=np.uint8))
    assert ring.dropped_samples == 64
    assert ring.high_water_chunks == 2
    assert ring.pop().samples[0] == 1
    assert ring.pop().samples[0] == 2
    assert ring.pop() is None
    assert ring.push(192, np.full(64, 4, dtype=np.uint8))
    assert ring.pop().first_sample == 192


def test_invalid_queue_configuration_and_bad_chunk_rejected():
    with pytest.raises(ValueError):
        BoundedChunkRing(slots=1)
    with pytest.raises(ValueError):
        BoundedChunkRing(max_chunk_samples=8192)
    ring = BoundedChunkRing()
    with pytest.raises(ValueError):
        ring.push(0, np.zeros((2, 128), dtype=np.uint8))
    with pytest.raises(ValueError):
        ring.push(-1, np.zeros(128, dtype=np.uint8))
    with pytest.raises(ValueError):
        ring.push(0, np.zeros(0, dtype=np.uint8))
    with pytest.raises(ValueError):
        BoundedAX25Consumer(4000)
    with pytest.raises(ValueError):
        BoundedAX25Consumer(8000, window_samples=8192, hop_samples=8192)
