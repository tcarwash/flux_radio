#!/usr/bin/env python3
"""Leftover-data cleanup against the real firmware's CPS restore, on the virtual radio only.

Usage: k6_library_cleanup_smoke.py FIRMWARE.bin SPI_BACKUP.bin
The SPI backup is read, never written; it holds private calibration, so keep it out of Git.
"""
import argparse, json, tempfile
from pathlib import Path
from k6_system_install_smoke import SimCable, K6Board
from k6_user_store_migrate import BASE, END, objects
from k6_library_cleanup import clean, plan
from k6_install import InstallError


class Fast(SimCable):
    def read(self, addr, n, **kwargs):   # simulator-side inspection, not wire throughput
        return bytes(self.board.flash_data[addr:addr + n])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("firmware", type=Path)
    p.add_argument("spi", type=Path)
    a = p.parse_args()
    original = a.spi.read_bytes()
    drop, expected, _, _ = plan(original[BASE:END])
    assert drop, "backup has no leftover data to exercise"
    kept = {i: b for i, b in objects(original[BASE:END]).items() if i not in drop}
    work = Path(tempfile.mkdtemp(prefix="flux-cleanup-smoke-"))

    board = K6Board(a.firmware, spi_image=a.spi, collect_mmio=False)
    board.flash_data[:] = original
    cable = Fast(board)
    assert clean(cable, "SIM", log=lambda *x: None, backup_dir=work) == drop
    assert bytes(board.flash_data) == original, "preview wrote to flash"

    # Interrupt mid-transfer, then resume from the journal with a fresh session.
    real_call, sent = cable.call, [0]
    def flaky(op, addr=0, data=b""):
        if op == 0x88:
            sent[0] += 1
            if sent[0] == 40:
                raise InstallError("simulated cable drop")
        return real_call(op, addr, data)
    cable.call = flaky
    try:
        clean(cable, "SIM", apply=True, log=lambda *x: None, backup_dir=work)
    except InstallError:
        pass
    else:
        raise AssertionError("interruption not simulated")
    assert bytes(board.flash_data[BASE:END]) not in (original[BASE:END], expected)
    journal = next(work.glob("flux-library-cleanup-*.json"))
    assert json.loads(journal.read_text())["status"] == "pending"
    partial = bytes(board.flash_data)
    board = K6Board(a.firmware, spi_image=a.spi, collect_mmio=False)
    board.flash_data[:] = partial
    cable = Fast(board)
    clean(cable, "SIM", recover=journal, log=lambda *x: None, backup_dir=work)
    assert json.loads(journal.read_text())["status"] == "complete"
    flash = bytes(board.flash_data)
    assert flash[BASE:END] == expected and objects(flash[BASE:END]) == kept
    assert flash[:BASE] == original[:BASE] and flash[END:] == original[END:], "outside library changed"
    assert flash[0xF000:0x10000] == original[0xF000:0x10000]
    assert clean(cable, "SIM", log=lambda *x: None, backup_dir=work) == []

    # Uninterrupted apply on a fresh board.
    board = K6Board(a.firmware, spi_image=a.spi, collect_mmio=False)
    board.flash_data[:] = original
    cable = Fast(board)
    assert clean(cable, "SIM", apply=True, log=lambda *x: None, backup_dir=work / "b") == drop
    assert bytes(board.flash_data[BASE:END]) == expected
    print(f"PASS: removed {len(drop)} leftover objects ({', '.join(map(str, drop))}); "
          f"{len(kept)} kept byte-identical; preview read-only; interrupted run recovered; outside library unchanged")


if __name__ == "__main__":
    main()
