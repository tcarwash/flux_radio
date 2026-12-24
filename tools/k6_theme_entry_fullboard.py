#!/usr/bin/env python3
"""Exact-image check that VFO digit entry keeps the Designer theme, virtual K6 only.

Types a frequency under one theme per frequency font (big, 6x10, custom), then a
channel number, and requires that nothing outside the widget being typed into
changes. The
factory standby screen moves the whole layout, so falling back to it fails.
"""
from __future__ import annotations
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
from k6_install import crc16_xmodem
from k6_theme_package import V10_FLAT_OFF, pack
from k6_user_store_migrate import BASE, END, compact

MARKER = "custom-00-c0f0fcfefcf0c000"
DIGIT_FONT = "".join(f"{(0xff if r in (0, 11) else 0x81 | n << 1):02x}" for n in range(11) for r in range(12))


def custom_font_theme():
    """Default widget positions with both frequencies in the theme's own font."""
    packed = pack(MARKER)
    flat = bytearray(packed[V10_FLAT_OFF:V10_FLAT_OFF + 160])
    for at in range(0, 160, 5):
        if flat[at] in (8, 13):
            flat[at + 1], flat[at + 3] = 54, 2
    return f"{MARKER}-f{DIGIT_FONT}-w{flat.hex()}"


FREQUENCY, CHANNEL = 8, 7  # VFO A widget sources
CASES = {  # theme token, widget source, its font, its size, setup key, typed digits
    "big": (MARKER, FREQUENCY, 0, (82, 17), None, "14652"),
    "6x10": (MARKER + "-1000", FREQUENCY, 1, (54, 10), None, "14652"),
    "custom": (custom_font_theme(), FREQUENCY, 2, (72, 12), None, "14652"),
    "channel": (MARKER, CHANNEL, 0, (30, 8), "VM", "12"),
}


def frame(board):
    ram, reverse = board.screen.snapshot()
    return [[int(bool(ram[y // 8][4 + (x if reverse else 127 - x)] & (1 << (y % 8))))
             for x in range(128)] for y in range(64)]


def run(image, token, source, font, setup, digits):
    from sim.k6emu.__main__ import K6Board
    theme = pack(token, name="Entry Theme")
    records = [theme[at:at + 5] for at in range(V10_FLAT_OFF, V10_FLAT_OFF + 160, 5)]
    widget = next(r for r in records if r[0] == source)
    if widget[3] != font:
        raise RuntimeError(f"Theme compiled with font {widget[3]}, wanted {font}")
    spi = bytearray(b"\xff" * (2 * 1024 * 1024))
    spi[32:64] = bytes.fromhex("0020651400206514") + bytes(24)  # channel 1, 146.52 MHz
    spi[0xb000:0xb004] = b"AURA"
    spi[BASE:END] = compact({31: theme})[0]
    payload = bytearray(212)
    payload[161] = (33 << 2) | 2  # Theme 33 selects Designer library slot 31.
    spi[0x9010:0x9010 + 212] = payload
    spi[0x9010 + 212:0x9010 + 214] = crc16_xmodem(payload).to_bytes(2, "little")
    with tempfile.TemporaryDirectory(prefix="flux-theme-entry-") as temp:
        seed = Path(temp) / "spi.bin"
        seed.write_bytes(spi)
        with open(os.devnull, "w") as quiet, contextlib.redirect_stdout(quiet):
            board = K6Board(image, spi_image=seed, adc_inputs={0: 0, 1: 4095}, collect_mmio=False)

            def step(cycles):
                board.run(cycles, 2048)
                if board.fault or board.powered_off:
                    raise RuntimeError(f"CPU fault: {board.fault}")

            def tap(key):
                board.press_key(key, True)
                step(3_000_000)
                board.press_key(key, False)
                step(8_000_000)

            for _ in range(18):
                step(12_000_000)
            if setup:
                tap(setup)
            frames = {"idle": frame(board)}
            typed = ""
            for key in digits:
                tap(key)
                typed += key
                frames[typed] = frame(board)
    return frames, tuple(widget[1:3])


def check(frames, at, size):
    (x0, y0), (w, h) = at, size
    idle, last = frames["idle"], frames["idle"]
    for typed, now in frames.items():
        if typed == "idle":
            continue
        outside = [(x, y) for y in range(64) for x in range(128)
                   if now[y][x] != idle[y][x] and not (x0 <= x < x0 + w and y0 <= y < y0 + h)]
        if outside:
            raise RuntimeError(f"{typed}: {len(outside)} pixels changed outside the entry widget")
        if now == last:
            raise RuntimeError(f"{typed}: digit not shown")
        last = now


def save(path, frames, scale=4):
    """Write the frames side by side as a PGM for a quick look."""
    names = list(frames)
    rows = [sum(([255 - 230 * p for p in frames[n][y] for _ in range(scale)] + [160] * 8 for n in names), [])
            for y in range(64) for _ in range(scale)]
    path.write_bytes(f"P5\n{len(rows[0])} {len(rows)}\n255\n".encode() + b"".join(map(bytes, rows)))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("image", type=Path)
    p.add_argument("--frames", type=Path, help="directory for PGM frame strips")
    p.add_argument("--observe-only", action="store_true", help="save frames without checking them")
    a = p.parse_args()
    for name, (token, source, font, size, setup, digits) in CASES.items():
        shots, at = run(a.image, token, source, font, setup, digits)
        if a.frames:
            a.frames.mkdir(parents=True, exist_ok=True)
            save(a.frames / f"{name}.pgm", {k: shots[k] for k in ("idle", digits[:1], digits[:4])})
        if not a.observe_only:
            check(shots, at, size)
    print(json.dumps({"passed": not a.observe_only, "cases": list(CASES),
                      "image_sha256": hashlib.sha256(a.image.read_bytes()).hexdigest(),
                      "no_physical_hardware": True}, indent=2))
