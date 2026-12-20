#!/usr/bin/env python3
"""Preview Designer colors in RAM on a UV-21 with verified Flux theme UART.

This is NOT firmware flashing or a signed theme installer. The command is
ignored by older firmware. --apply must be explicit and names the cable port.
Source .fluxdesign.json stays non-installable and K6T remains unchanged.
"""
from __future__ import annotations

import argparse
import binascii
import json
from pathlib import Path

try:
    from flux_theme_design import ROLES, parse_design
except ImportError:  # Python package test imports relative to tools/
    from tools.flux_theme_design import ROLES, parse_design


def rgb565(value: str) -> int:
    if not isinstance(value, str) or len(value) != 7 or value[0] != "#":
        raise ValueError("expected #RRGGBB")
    try:
        v = int(value[1:], 16)
    except ValueError as exc:
        raise ValueError("invalid RGB hex") from exc
    r, g, b = (v >> 16) & 255, (v >> 8) & 255, v & 255
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)


def palette_bytes(palette: dict) -> bytes:
    if set(palette) != set(ROLES):
        raise ValueError("source palette roles missing or unexpected")
    colors = [rgb565(palette[r]) for r in ROLES]
    if len({colors[0], colors[1]}) != 2:
        raise ValueError("background and foreground merge in RGB565")
    if any(colors[0] == colors[i] for i in (2, 5, 6)):
        raise ValueError("background merges with accent, waterfall or warning")
    return b"".join(v.to_bytes(2, "big") for v in colors)


def command_from_palette(palette: dict) -> str:
    data = palette_bytes(palette)
    return "th set " + data.hex() + " " + f"{binascii.crc_hqx(data, 0):04x}"


def palette_asset(raw: bytes) -> bytes:
    """Offline FPA1 palette projection; not a signed or installable K6T."""
    data = b"FPA1" + palette_bytes(parse_design(raw)["palette"])
    return data + binascii.crc_hqx(data, 0).to_bytes(2, "big")


def layout_asset(raw: bytes) -> bytes:
    """FPL1 portrait projection: native fonts, frequency anchors, K6 focus art.

    Arbitrary K6 background layers, custom font pixels and other widget
    positions remain in the design source, not in this bounded projection.
    """
    from k6_feature_packs import THEME_EDITOR_PRESETS, theme_widgets
    from k6_theme_package import migrate
    doc = parse_design(raw)
    token = doc["source"]["k6_theme"]
    token = THEME_EDITOR_PRESETS.get(token, token)
    parts = token.split("-")
    flags = int(parts[1][0]) | (int(parts[1][1]) << 1)
    marker = bytes.fromhex(parts[2])
    if not flags and not any(marker):
        raise ValueError("layer-only focus markers need a future bitmap adapter")
    widgets = theme_widgets(migrate(token))
    by_id = {widgets[i]: widgets[i+1:i+5] for i in range(0, len(widgets), 5)}
    xs, fonts = [], []
    for sid in (8, 13):
        x, _, font, _ = by_id[sid]
        native = 1 if font == 1 else 2
        # Reserve the left label area, and keep the native digits on-screen.
        xs.append(max(24, min(56 if native == 2 else 84, x + 12)))
        fonts.append(native)
    data = (b"FPL1" + palette_bytes(doc["palette"]) +
            bytes([flags, *xs, *fonts]) + marker)
    return data + binascii.crc_hqx(data, 0).to_bytes(2, "big")


def command_from_design(raw: bytes) -> str:
    doc = parse_design(raw)
    return command_from_palette(doc["palette"])


def transmit(port: str, command: str, timeout=3.0) -> str:
    """Send only a complete RAM palette command; expect explicit firmware ACK."""
    if not command.startswith("th set ") and command not in ("th reset", "th ?"):
        raise ValueError("not a safe Designer preview command")
    try:
        import serial
    except ImportError as exc:
        raise RuntimeError("pyserial is required to use --apply") from exc
    # Require explicit CLI opt-in: no bootloader command, no image, no
    # authentication key and no SPI flash write is ever sent.
    # Open the cable with modem-control outputs deasserted. pyserial's
    # default RTS/DTR levels can pulse before userspace reconfigures them;
    # choose the safe state before opening the port (where supported).
    cable = serial.Serial(port=None, baudrate=115200, timeout=timeout,
                          write_timeout=timeout)
    cable.port = port
    cable.rts = False
    cable.dtr = False
    try:
        cable.open()
        cable.reset_input_buffer()
        cable.write((command + "\n").encode("ascii"))
        cable.flush()
        expected = "th ok custom" if command.startswith("th set ") else (
            "th ok reset" if command == "th reset" else "th status")
        for _ in range(12):
            line = cable.readline().decode("ascii", "replace").strip()
            if line.startswith("th bad"):
                raise RuntimeError("UV-21 rejected theme: " + line)
            if line.startswith(expected):
                return line
    finally:
        cable.close()
    raise TimeoutError("No matching UV-21 theme acknowledgement; confirm firmware and cable")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("design", nargs="?", type=Path, help=".fluxdesign.json source")
    p.add_argument("--layout-asset", type=Path, help="write offline FPL1 portrait projection")
    p.add_argument("--apply", action="store_true", help="send live RAM palette (no flash)")
    p.add_argument("--port", help="explicit UV-21 serial device at 115200 baud")
    p.add_argument("--reset", action="store_true", help="revert to built-in palette in RAM")
    p.add_argument("--status", action="store_true", help="query firmware theme state")
    args = p.parse_args(argv)
    if sum((args.design is not None,args.reset,args.status)) != 1:
        p.error("choose exactly one design file, --reset, or --status")
    if args.apply and not args.port:
        p.error("--apply requires an explicit --port")
    if args.port and not args.apply:
        p.error("--port requires --apply")
    if args.layout_asset:
        if not args.design or args.apply:
            p.error("--layout-asset requires a design source and cannot send to a radio")
        args.layout_asset.write_bytes(layout_asset(args.design.read_bytes()))
        print(f"Offline FPL1 asset: {args.layout_asset}")
        return 0
    cmd = ("th reset" if args.reset else "th ?" if args.status
           else command_from_design(args.design.read_bytes()))
    if args.apply:
        print(transmit(args.port, cmd))
    else:
        print(cmd)
        print("DRY RUN: command not sent; preview persists only until reset/reboot.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
