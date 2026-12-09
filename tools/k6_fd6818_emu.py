#!/usr/bin/env python3
"""Exercise the original-FD6818 RX-only image in the local K6 emulator.

Never opens a physical serial port or transmits. The injected RF identity and
RSSI are synthetic; actual bench observations must be recorded separately.
"""
import argparse
import contextlib
import io
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.k6emu.__main__ import K6Board, SPI1
IMAGE = ROOT / "radios/k6/fd6818/build/flux-k6-fd6818-rx-only.bin"


def emulate(image=IMAGE, chip=0x4819, rssi_dbm=-70, spi_image=None, instructions=700000):
    if chip not in (0x4819, 0x4829, 0xffff):
        raise ValueError("unsupported synthetic test chip id")
    if not -174 <= rssi_dbm <= 81:
        raise ValueError("synthetic RSSI exceeds 9-bit decoder")
    if not 1 <= instructions <= 20_000_000:
        raise ValueError("invalid emulator instruction budget")
    b = K6Board(Path(image), collect_mmio=False, spi_image=spi_image)
    b.fd_regs[0] = chip
    b.fd_regs[0x67] = ((rssi_dbm + 174) << 1) & 0x1fe
    with contextlib.redirect_stdout(io.TextIOWrapper(io.BytesIO())):
        b.run(instructions)
    uart = bytes(b.uart_tx).decode("ascii", errors="replace")
    bad_tx_states = [(reg, value) for reg, value in b.fd_writes
                     if reg == 0x30 and (value & 0x000e)]
    # Any use of SPI1 is suspicious in this image; it does not have storage.
    result = {
        "chip_id": hex(chip),
        "injected_rssi_dbm": rssi_dbm,
        "instructions": b.instructions,
        "fault": b.fault,
        "uart": uart,
        "rf_register_writes": len(b.fd_writes),
        "unsafe_tx_state_writes": bad_tx_states,
        "spi1_bytes": len(b.spi_tx[SPI1]),
        "flash_write_enable": b.flash_wel,
        "screen_spi_operations": len(b.lcd_trace),
        "expected_chip_accepted": "RX START 162550000" in uart,
        "pass": (b.fault is None and not bad_tx_states
                 and not b.flash_wel and not b.spi_tx[SPI1]
                 and ("RX START 162550000" in uart) == (chip == 0x4819)
                 and (chip != 0x4819 or f"RX 162550000 {rssi_dbm}" in uart)),
    }
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--image", type=Path, default=IMAGE)
    p.add_argument("--spi-image", type=Path, help="optional 2MiB NOR image (private)")
    p.add_argument("--chip", type=lambda s: int(s, 0), default=0x4819)
    p.add_argument("--rssi-dbm", type=int, default=-70)
    p.add_argument("--instructions", type=int, default=700000)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    r = emulate(a.image, a.chip, a.rssi_dbm, a.spi_image, a.instructions)
    if a.out:
        a.out.write_text(json.dumps(r, indent=2) + "\n")
    print(json.dumps(r, indent=2))
    if not r["pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
