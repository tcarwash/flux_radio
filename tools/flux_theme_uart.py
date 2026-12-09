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


def command_from_palette(palette: dict) -> str:
    if set(palette) != set(ROLES):
        raise ValueError("source palette roles missing or unexpected")
    colors = [rgb565(palette[r]) for r in ROLES]
    if len({colors[0], colors[1]}) != 2:
        raise ValueError("background and foreground merge in RGB565")
    if any(colors[0] == colors[i] for i in (2, 5, 6)):
        raise ValueError("background merges with accent, waterfall or warning")
    data = b"".join(v.to_bytes(2, "big") for v in colors)
    return "th set " + data.hex() + " " + f"{binascii.crc_hqx(data, 0):04x}"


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
