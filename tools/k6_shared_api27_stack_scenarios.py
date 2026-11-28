#!/usr/bin/env python3
"""Offline K6 shared-API27 stack watermark scenarios (not a worst-case proof).

Exercises the real linked app's VFO key scans and simulated cable entry using
the Cortex-M0 emulator and an ephemeral empty KUL2 bank. No radio, physical
serial, actual TX, or persistent SPI writes. This does NOT execute installed
modem modules or full live-serial installation and therefore cannot authorize
a firmware release.
"""
from pathlib import Path
import argparse
import json
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from k6_shared_api27_link_gate import verify
from k6_user_store_migrate import compact, BASE, END


def measure(board, floor: int, top: int, phase: str) -> dict:
    stack = bytes(board.uc.mem_read(floor, top - floor))
    painted = 0
    while painted + 4 <= len(stack) and stack[painted:painted+4] == b"\xa5" * 4:
        painted += 4
    result = dict(phase=phase, virtual_ms=round(board.cycles / 96000, 2),
                  stack_painted_bytes=painted,
                  stack_used_highwater_bytes=len(stack)-painted,
                  fault=board.fault, powered_off=board.powered_off,
                  pending_uart_rx=len(board.uart_rx),
                  uart_tx_bytes=len(board.uart_tx))
    if board.fault or board.powered_off or painted < 512:
        raise RuntimeError(f"CPU fault, shutdown or stack guard breached: {result}")
    return result


def exercise(image: Path, elf: Path) -> dict:
    # Fail early if this isn't the C-owned API27 build.
    gate = verify(elf, image)
    from sim.k6emu.__main__ import K6Board
    symbols = {}
    for line in subprocess.check_output(["llvm-nm", "-S", str(elf)], text=True).splitlines():
        fields = line.split()
        if len(fields) == 4:
            symbols[fields[-1]] = int(fields[0], 16)
    floor, top = symbols["__euninit"], symbols["_stack_start"]
    with tempfile.TemporaryDirectory() as directory:
        spi = bytearray(b"\xff" * (2 * 1024 * 1024))
        spi[0xb000:0xb004] = b"AURA"
        spi[BASE:END] = compact({})[0]
        tmp = Path(directory) / "spi.bin"
        tmp.write_bytes(spi)
        board = K6Board(image, spi_image=tmp, adc_inputs={0: 0, 1: 0},
                        collect_mmio=False)
        board.run(60_000_000, 2048)
        phases = [measure(board, floor, top, "idle-battery")]
        for key in ("up", "down", "menu", "exit"):
            board.press_key(key, True)
            board.run(3_000_000, 2048)
            board.press_key(key, False)
            board.run(3_000_000, 2048)
            phases.append(measure(board, floor, top, f"key-{key}"))
        prior = len(board.uart_tx)
        board.inject_uart_rx(b"PROGRAMBF-K6BLWF")
        board.run(12_000_000, 2048)
        phases.append(measure(board, floor, top, "cable-handshake"))
        if board.uart_rx or len(board.uart_tx) <= prior:
            raise RuntimeError("virtual cable handshake was not processed")
    return dict(gate=gate, phases=phases,
                minimum_painted_stack=min(s["stack_painted_bytes"] for s in phases),
                runtime_stack_qualified=False,
                missing_scenarios=["module execution", "live serial installation",
                                   "modem RX/TX", "combined IRQ and serial load"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("elf", type=Path)
    args = parser.parse_args()
    print(json.dumps(exercise(args.image, args.elf), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
