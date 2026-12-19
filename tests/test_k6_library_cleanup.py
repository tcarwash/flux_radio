import math, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from k6_library_cleanup import LEFTOVER_BYTES, _INDEX, _STEP, adpcm_roughness, is_leftover, plan
from k6_user_store_migrate import compact, objects


def ima_encode(samples):
    pred, index, nibbles = 0, 0, []
    for x in samples:
        step, diff, nib = _STEP[index], x - pred, 0
        if diff < 0: nib, diff = 8, -diff
        for bit, part in ((4, step), (2, step >> 1), (1, step >> 2)):
            if diff >= part: nib |= bit; diff -= part
        d = step >> 3
        if nib & 4: d += step
        if nib & 2: d += step >> 1
        if nib & 1: d += step >> 2
        pred = max(-2048, min(2047, pred - d if nib & 8 else pred + d))
        index = max(0, min(88, index + _INDEX[nib]))
        nibbles.append(nib)
    return bytes(nibbles[i] | nibbles[i + 1] << 4 for i in range(0, len(nibbles), 2))


def voice_like():
    n = LEFTOVER_BYTES * 2
    return ima_encode([int(900 * math.sin(i / 9) * math.sin(i / 700) + 300 * math.sin(i / 3.1)) for i in range(n)])


def test_audio_is_leftover_but_random_and_typed_objects_are_not():
    audio = voice_like()
    assert len(audio) == LEFTOVER_BYTES and adpcm_roughness(audio) < 0.5
    assert is_leftover(3, audio) and is_leftover(12, audio)
    assert not is_leftover(3, os.urandom(LEFTOVER_BYTES))          # opaque but not audio: keep
    assert not is_leftover(3, b"K6M" + audio[3:])                  # any Flux object magic: keep
    assert not is_leftover(3, audio[:-1])                          # not a whole legacy slot: keep
    assert not is_leftover(40, audio)                              # system IDs are never touched
    assert not is_leftover(3, b"\xff" * LEFTOVER_BYTES)


def test_plan_drops_only_leftovers_and_keeps_everything_else_exactly():
    audio = voice_like()
    module = b"K6M\x01" + os.urandom(900)
    opaque = os.urandom(LEFTOVER_BYTES)
    bank, _ = compact({0: module, 4: audio, 9: audio, 11: opaque, 241: b"K6CG" + bytes(60)})
    drop, new, before, after = plan(bank)
    assert drop == [4, 9]
    assert objects(new) == {0: module, 11: opaque, 241: b"K6CG" + bytes(60)}
    assert after["free"] - before["free"] == 2 * LEFTOVER_BYTES
    assert plan(new)[0] == []
