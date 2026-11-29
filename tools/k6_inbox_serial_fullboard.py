#!/usr/bin/env python3
"""True Cortex-M0 serial Inbox diagnostic and local-only ACK regression.

Tests the exact ELF + binary using an ephemeral Unicorn K6Board, virtual
USART1 transport, and a synthetic 2 MiB SPI. Never opens a physical radio,
never transmits RF, and never mutates the original user's library.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time as real_time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]


def exercise(image: Path, elf: Path) -> dict:
    from sim.k6emu.__main__ import K6Board
    from tools.k6_shared_api27_cable_scenarios import VirtualPort
    import k6_install
    import k6_live
    from k6_native_inbox_link_gate import gate
    from k6_user_store_migrate import BASE, END, compact

    gate_info = gate(elf, image)
    sym = {}
    for row in subprocess.check_output(["llvm-nm", "-S", str(elf)], text=True).splitlines():
        parts = row.split()
        if len(parts) == 4:
            sym[parts[-1]] = (int(parts[0], 16), int(parts[1], 16))
    if "k6_inbox_test_publish" not in sym:
        raise ValueError("Diagnostic-only serial publisher absent")
    if sym["K6_SHARED_RESIDENT"][1] != 976:
        raise ValueError("Wrong shared-resident ABI")
    mailbox = sym["K6_SHARED_RESIDENT"][0] + 708
    with tempfile.TemporaryDirectory(prefix="k6-inbox-serial-") as td:
        spi = bytearray(b"\xff" * (2 * 1024 * 1024))
        spi[0xb000:0xb004] = b"AURA"
        spi[BASE:END] = compact({})[0]
        seed = Path(td) / "synthetic.spi"
        seed.write_bytes(spi)
        with open(os.devnull, "w") as quiet, contextlib.redirect_stdout(quiet):
            board = K6Board(image, spi_image=seed, adc_inputs={0: 0, 1: 4095},
                            collect_mmio=False)
            port = VirtualPort(board)
            port.advance(70_000_000)
            original_k6_time = k6_install.time
            original_live_time = k6_live.time
            virtual_time = SimpleNamespace(monotonic=port.monotonic, sleep=port.sleep,
                                            time=real_time.time)
            k6_install.time = virtual_time
            k6_live.time = virtual_time
            try:
                link = k6_live.LiveLink(port)
                if link.status()["transmitting"]:
                    raise RuntimeError("Virtual radio was transmitting")
                def counts():
                    return list(board.uc.mem_read(mailbox + 12, 2))
                if counts() != [0, 0]:
                    raise RuntimeError("Inbox not empty at healthy boot")
                first = link.inbox_test(1)
                if first["result"] != "created" or counts() != [1, 1]:
                    raise RuntimeError(f"Serial publish failed {first} / {counts()}")
                repeated = link.inbox_test(1)
                if repeated["result"] != "duplicate" or counts() != [1, 1]:
                    raise RuntimeError("Duplicate message changed resident unread count")
                link.virtual_key("MENU")
                port.advance(9_000_000)
                link.virtual_key("DOWN")
                port.advance(7_000_000)
                link.virtual_key("DOWN")
                port.advance(7_000_000)
                link.virtual_key("MENU")  # enter Inbox from launcher, permitted
                port.advance(7_000_000)
                # Serial MENU while in Inbox must be rejected; local MENU ACKs.
                remote_ack_denied = False
                try:
                    link.virtual_key("MENU")
                except k6_install.InstallError:
                    remote_ack_denied = True
                if not remote_ack_denied or counts() != [1, 1]:
                    raise RuntimeError("Remote MENU incorrectly acknowledged notice")
                def physical(key):
                    board.press_key(key, True)
                    port.advance(3_000_000)
                    board.press_key(key, False)
                    port.advance(7_000_000)
                physical("MENU")
                if counts() != [1, 0]:
                    raise RuntimeError("Physical MENU failed to acknowledge")
                remote_delete_denied = False
                try:
                    link.virtual_key("POUND")
                except k6_install.InstallError:
                    remote_delete_denied = True
                if not remote_delete_denied or counts() != [1, 0]:
                    raise RuntimeError("Remote # incorrectly dismissed notice")
                physical("#")
                if counts() != [0, 0]:
                    raise RuntimeError("Physical # did not dismiss notice")
                physical("EXIT")
                physical("EXIT")
                if link.status()["transmitting"]:
                    raise RuntimeError("Virtual radio keyed during Inbox test")
            finally:
                k6_install.time = original_k6_time
                k6_live.time = original_live_time
            if board.fault or board.powered_off:
                raise RuntimeError(f"CPU fault: {board.fault}")
            if spi != board.flash_data:
                raise RuntimeError("Inbox serial test unexpectedly wrote virtual SPI")
            return {
                "passed": True, "linked_flash_free": gate_info["flash_free"],
                "serial_message": "SERIAL TEST 1", "serial_created": True,
                "serial_duplicate_deduped": True,
                "remote_menu_ack_denied": remote_ack_denied,
                "remote_pound_dismiss_denied": remote_delete_denied,
                "physical_menu_acked": True, "physical_pound_dismissed": True,
                "no_spi_mutations": True, "no_radio_tx": True,
                "virtual_ms": round(board.cycles / 96000, 1),
                "no_physical_hardware": True,
            }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("elf", type=Path)
    args = parser.parse_args()
    print(json.dumps(exercise(args.image, args.elf), indent=2))
