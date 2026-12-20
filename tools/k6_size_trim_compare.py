#!/usr/bin/env python3
"""Compare two K6 images of the same source on the emulator (size work only).

Boots both with identical virtual SPI contents (blank, then seeded VFO, channel
and settings records), and compares the App state, the LCD and every framed
cable reply, including those served while a module runs. Build identity bytes
in the INFO reply are ignored. Emulator only: no radio, no RF.
"""
import argparse
import json
from pathlib import Path
import random
import re
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
from k6_install import crc16_xmodem  # noqa: E402
from k6_live import BURST, CAPS, INFO, READ, RUN, SCREENSHOT, STATUS, request_bytes  # noqa: E402
from sim.k6emu.__main__ import K6Board, overlay_module_bundle  # noqa: E402

VFO, SETTINGS, CHANNEL_STATE = (0x8000, 64), (0x9000, 212), (0xE000, 8)
HEADER = 16


def put_region(spi, region, payload):
    """One wear-leveled record: slot 0, with its CRC."""
    base, size = region
    assert len(payload) == size
    spi[base + HEADER:base + HEADER + size + 2] = payload + struct.pack("<H", crc16_xmodem(payload))


def digits(value, n):
    return bytes(int(c) for c in f"{value:0{n}d}")


def seeded_spi(seed):
    from k6_module_run_screenshots import blank_spi
    spi = blank_spi()
    if seed == 0:
        return spi
    r = random.Random(seed)
    vfo = b""
    for band in (14_400_000, 43_000_000):
        record = bytearray(32)
        record[0:8] = digits(band + r.randrange(0, 400_000), 8)
        record[14] = r.randrange(3) << 5 | 0x1F
        record[16] = r.randrange(3)
        record[17] = r.choice((0, 0x40))
        record[19] = r.randrange(8)
        record[20:27] = digits(r.randrange(0, 50_000), 7)
        vfo += record
    put_region(spi, VFO, vfo)
    channel = bytearray(32)
    for at, hz in ((0, 14652000), (4, 14592000)):
        channel[at:at + 4] = bytes.fromhex(f"{hz:08d}")[::-1]
    channel[12] = 0x1F
    channel[20:32] = b"SIMPLEX TEST"[:r.choice((5, 9, 12))].ljust(12, b"\0")
    spi[3 * 32:4 * 32] = channel
    put_region(spi, CHANNEL_STATE, bytes((seed & 1, 3, 0, 0, 0, 0, r.randrange(2), 0)))
    put_region(spi, SETTINGS, bytes(r.randrange(0, 3) for _ in range(SETTINGS[1])))
    return spi


def frames(data):
    """CRC-valid CPS frames in a UART capture that also holds text lines."""
    out, i = [], 0
    while i + 8 <= len(data):
        n = struct.unpack(">H", data[i + 4:i + 6])[0]
        end = i + 8 + n
        if data[i] == 0xA6 and n <= 260 and end <= len(data) and \
                crc16_xmodem(data[i + 1:end - 2]) == struct.unpack(">H", data[end - 2:end])[0]:
            out.append((data[i + 1], data[i + 2:i + 4].hex(), bytes(data[i + 6:end - 2])))
            i = end
        else:
            i += 1
    return out


def app_symbol(elf):
    for line in subprocess.check_output(["llvm-nm", "-S", "-C", str(elf)], text=True).splitlines():
        m = re.match(r"^([0-9a-f]+) ([0-9a-f]+) \w aura::APP_SLOT$", line)
        if m:
            return int(m[1], 16), int(m[2], 16)
    raise SystemExit(f"no APP_SLOT in {elf}")


def run_ms(board, ms):
    end = board.cycles + ms * 96_000
    while board.cycles < end and not board.fault and not board.powered_off:
        board.run(12_000, 2048)
    if board.fault:
        raise SystemExit(f"firmware fault: {board.fault}")


def observe(image, elf, spi, bundle, temp):
    spi = bytearray(spi)
    slots = overlay_module_bundle(spi, bundle, None, None) if bundle else []
    path = temp / "spi.bin"
    path.write_bytes(spi)
    board = K6Board(image, spi_image=path, collect_mmio=False)
    run_ms(board, 9000)
    at, size = app_symbol(elf)
    seen = {"app": bytes(board.uc.mem_read(at, size)), "lcd": board.screen.ppm()}
    replies, seq = [], 0

    def ask(cmd, arg=0, ms=400):
        nonlocal seq
        seq += 1
        mark = len(board.uart_tx)
        board.inject_uart_rx(request_bytes(cmd, seq, arg))
        run_ms(board, ms)
        got = frames(bytes(board.uart_tx[mark:]))
        # INFO carries the build identity in its last 8 bytes.
        replies.append((cmd, [(c, a, d[:-8] if c == INFO else d) for c, a, d in got]))

    for cmd, arg in ((CAPS, 0), (INFO, 0), (STATUS, 0), (READ, 0x40), (READ, 0x9000),
                     (READ, 3), (SCREENSHOT, 0), (BURST, 2 << 15 | 0x200), (0x3F, 0)):
        ask(cmd, arg)
    if slots:
        ask(RUN, slots[0][0] | 0x100, 2500)
        for cmd in (CAPS, INFO, STATUS, SCREENSHOT, READ):
            ask(cmd, 0, 900)
    seen["replies"] = replies
    return seen


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("old", type=Path, help="folder with firmware.bin and aura.elf")
    p.add_argument("new", type=Path)
    p.add_argument("--bundle", type=Path, help="module bundle to run")
    p.add_argument("--seeds", type=int, default=4)
    args = p.parse_args()
    ok = True
    with tempfile.TemporaryDirectory(prefix="k6-size-trim-") as folder:
        for seed in range(args.seeds):
            a, b = (observe(d / "firmware.bin", d / "aura.elf", seeded_spi(seed), args.bundle, Path(folder))
                    for d in (args.old, args.new))
            app = [i for i, (x, y) in enumerate(zip(a["app"], b["app"])) if x != y]
            diff = [(hex(x[0]), x[1], y[1]) for x, y in zip(a["replies"], b["replies"]) if x != y]
            print(json.dumps({"seed": seed, "app_offsets_differing": app,
                              "app_values": [[a["app"][i], b["app"][i]] for i in app],
                              "lcd_same": a["lcd"] == b["lcd"],
                              "replies": [(hex(c), len(r)) for c, r in b["replies"]],
                              "reply_differences": repr(diff)[:1500] if diff else 0}))
            ok &= a["lcd"] == b["lcd"] and not diff
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
