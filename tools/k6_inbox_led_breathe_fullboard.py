#!/usr/bin/env python3
"""True linked Cortex-M0 GPIOB PB7 / Inbox white-LED integration check.

All serial and GPIO activity occurs in an ephemeral Unicorn K6Board.
No real radio, PTT, SDR or physical SPI.
"""
from __future__ import annotations
import contextlib
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tools")]


def simulate(image:Path,elf:Path)->dict:
    import k6_install
    from tools.k6_shared_api27_cable_scenarios import VirtualPort
    from k6_live import LiveLink
    from k6_native_inbox_link_gate import gate
    from k6_user_store_migrate import BASE,END,compact
    from sim.k6emu.__main__ import K6Board
    from unicorn import UC_HOOK_MEM_WRITE
    from types import SimpleNamespace
    import time as real_time

    g=gate(elf,image)
    if not g["allowed"] or g["flash_free"]<512:
        raise RuntimeError("Unsafe size or single-owner resident gate")
    with tempfile.TemporaryDirectory(prefix="k6-led-") as t:
        spi=bytearray(b"\xff"*(2*1024*1024))
        spi[0xb000:0xb004]=b"AURA"
        spi[BASE:END]=compact({})[0]
        seed=Path(t)/"seed.spi"
        seed.write_bytes(spi)
        with open(os.devnull,"w") as quiet, contextlib.redirect_stdout(quiet):
            board=K6Board(image,spi_image=seed,adc_inputs={0:0,1:4095},
                          collect_mmio=False)
            port=VirtualPort(board)
            port.advance(70_000_000)
            edges=[]
            def gpio(uc,access,addr,size,value,_):
                if size!=4:return
                if addr==0x48000418 and (value&(1<<7)):
                    edges.append("on")
                if addr==0x48000428 and (value&(1<<7)):
                    edges.append("off")
            # GPIOB bit7 only, not GPIOF LCD backlight PF7, nor PA3 RX.
            board.uc.hook_add(UC_HOOK_MEM_WRITE,gpio,begin=0x48000418,
                              end=0x48000428)
            original=k6_install.time
            virtual=SimpleNamespace(monotonic=port.monotonic,sleep=port.sleep,
                                     time=real_time.time)
            k6_install.time=virtual
            try:
                link=LiveLink(port)
                assert not link.status()["transmitting"]
                port.advance(3_000_000)
                idle_edges=tuple(edges)
                if "on" in idle_edges:
                    raise RuntimeError("Flashlight lit without unread notices")
                result=link.inbox_test(1)
                if result["result"]!="created":
                    raise RuntimeError("Serial notification was not published")
                edges.clear()
                port.advance(22_000_000)
                lit_edges=tuple(edges)
                if lit_edges.count("on")<20 or lit_edges.count("off")<20:
                    raise RuntimeError("Unread breathing generated no PB7 PWM")
                if "on" not in lit_edges or "off" not in lit_edges:
                    raise RuntimeError("Missing PB7 PWM edge polarity")

                # The standard VFO SIDE1 default is LIGHT; toggle it on.
                edges.clear()
                link.virtual_key("SIDE1")
                port.advance(8_000_000)
                manual_edges=tuple(edges)
                if manual_edges.count("on")<1:
                    raise RuntimeError("Manual flashlight did not turn on")
                # Once SIDE1 took control the notification loop must not
                # pulse the white LED low again.
                if manual_edges[-1] != "on":
                    raise RuntimeError(
                        "Manual flashlight was overwritten or did not latch: "
                        +str({"last": manual_edges[-24:],
                              "on":manual_edges.count("on"),
                              "off":manual_edges.count("off")})
                    )
                # After the manual key has settled, all new PWM writes
                # must stop. A steady manual flashlight is never dimmed.
                edges.clear()
                port.advance(5_000_000)
                if edges:
                    raise RuntimeError("PWM continued to modify PB7 with LIGHT manually ON")
                link.virtual_key("SIDE1")
                port.advance(7_000_000)
                if edges.count("off")<1 or edges.count("on")<2:
                    raise RuntimeError("Unread breathing did not resume on manual OFF")
                if link.status()["transmitting"]:
                    raise RuntimeError("Inbox breathing unexpectedly transmitted")
            finally:
                k6_install.time=original
            if board.fault or board.powered_off:
                raise RuntimeError(f"CPU fault/off: {board.fault}")
            if board.flash_data!=spi:
                raise RuntimeError("Unexpected virtual SPI mutation")
            return {"passed":True,
                    "flash_margin":g["flash_free"],
                    "idle_led_off":True,
                    "white_pb7_pwm_on":lit_edges.count("on"),
                    "white_pb7_pwm_off":lit_edges.count("off"),
                    "manual_flashlight_priority":True,
                    "notification_resumes_after_manual_off":True,
                    "no_spi_mutations":True,
                    "no_tx":True,
                    "no_hardware":True,
                    "sha256":hashlib.sha256(image.read_bytes()).hexdigest()}

if __name__=="__main__":
    if len(sys.argv)!=3:raise SystemExit("usage: fullboard.py IMAGE ELF")
    print(json.dumps(simulate(Path(sys.argv[1]),Path(sys.argv[2])),indent=2))
