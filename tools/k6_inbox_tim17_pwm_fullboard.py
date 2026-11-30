#!/usr/bin/env python3
"""Native Cortex-M0 TIM17_CH1N/PB7 hardware-PWM register and ownership smoke test.

Emulator verifies register programming, single TIM17 owner, live serial
notification, manual flashlight override, and safe failure under interference.
Physical PB7 AF2 waveform is not emulated; this is not optical qualification.
"""
from __future__ import annotations
import contextlib
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time as real_time
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tools")]

GPIOB=0x48000400
RCC_APB2ENR=0x40021018
TIM17=0x40014800

def exercise(image:Path, elf:Path)->dict:
    import k6_install
    from k6_live import LiveLink
    from k6_native_inbox_link_gate import gate
    from k6_user_store_migrate import BASE,END,compact
    from sim.k6emu.__main__ import K6Board
    from tools.k6_shared_api27_cable_scenarios import VirtualPort

    linked=gate(elf,image)
    if not linked["allowed"] or linked["flash_free"]<512:
        raise RuntimeError("Native Inbox layout/flash threshold failed")
    with tempfile.TemporaryDirectory(prefix="flux-tim17-pwm-") as tmp:
        spi=bytearray(b"\xff"*(2*1024*1024))
        spi[0xb000:0xb004]=b"AURA"
        spi[BASE:END]=compact({})[0]
        seed=Path(tmp)/"test.spi";seed.write_bytes(spi)
        with open(os.devnull,"w") as quiet, contextlib.redirect_stdout(quiet):
            board=K6Board(image,spi_image=seed,adc_inputs={0:0,1:4095},
                          collect_mmio=False)
            port=VirtualPort(board);port.advance(70_000_000)
            initial=dict(board.regs)
            original=k6_install.time
            k6_install.time=SimpleNamespace(monotonic=port.monotonic,
                    sleep=port.sleep,time=real_time.time)
            try:
                link=LiveLink(port)
                if link.status()["transmitting"]:
                    raise RuntimeError("Virtual radio TX before notification")
                if board.regs.get(RCC_APB2ENR,0)&(1<<18):
                    raise RuntimeError("TIM17 clock enabled with no unread notice")

                # Simulate another owner already holding TIM17. The
                # indicator must fail dark without touching those registers.
                board.regs[RCC_APB2ENR]=board.regs.get(RCC_APB2ENR,0)|(1<<18)
                board.regs[TIM17]=0x42
                result=link.inbox_test(1)
                if result["result"]!="created":
                    raise RuntimeError("Notification did not publish")
                port.advance(5_000_000)
                if board.regs.get(TIM17)!=0x42 or ((board.regs.get(GPIOB,0)>>14)&3)!=1:
                    raise RuntimeError("Unread indicator stole another TIM17 owner's state")
                board.regs[RCC_APB2ENR]&=~(1<<18)
                board.regs[TIM17]=0
                port.advance(25_000_000)
                r=board.regs
                assert r.get(RCC_APB2ENR,0)&(1<<18), "TIM17 clock not acquired"
                assert r.get(TIM17,0)&1, "Timer not counting"
                assert r.get(TIM17+0x0c,0)==0, "Unexpected TIM17 IRQ or DMA"
                assert r.get(TIM17+0x28)==95 and r.get(TIM17+0x2c)==999, "Not 1 kHz"
                assert r.get(TIM17+0x20)==1<<2, "CH1N not enabled"
                assert r.get(TIM17+0x44,0)&(1<<15), "TIM17 BDTR MOE off"
                assert r.get(TIM17+0x18)==(6<<4)|(1<<3), "CH1N not PWM1"
                assert (r.get(GPIOB,0)>>14)&3==2, "PB7 not AF mode"
                assert (r.get(GPIOB+0x20,0)>>28)&15==2, "PB7 not AF2"
                first=r.get(TIM17+0x34,-1)
                if not 0<=first<=200:
                    raise RuntimeError(f"Invalid PWM duty {first}")
                port.advance(60_000_000)
                second=r.get(TIM17+0x34,-1)
                # The notification may enter at any phase of its 4s
                # envelope. The duty must change; it needn't rise if
                # the sample crosses the descending half.
                if second==first or not 0<=second<=200:
                    raise RuntimeError(f"PWM duty wasn't updated by the envelope {first}->{second}")

                # A cable-launched API1 module may also use TIM17. Verify
                # the real live RAM-run path releases the notification PWM
                # before transferring control, then reacquires afterward.
                from k6_install import k6mod
                source=ROOT/"c/k6/mod/led_timer_readonly_probe.c"
                probe_code,probe_entry=k6mod.build(source)
                probe_serial=max(1795999000,link.serial_watermark()+1)
                probe_image=k6mod.image(probe_code,probe_entry,probe_serial,None,level=1)
                probe=link.run_ram(probe_image,timeout=40.0)
                if not probe["returned"] or probe["result"]!=0:
                    raise RuntimeError(f"Temporary ownership probe did not return: {probe}")
                if "TIM17 clock OFF" not in probe["reports"]:
                    raise RuntimeError(f"RAM module inherited timer from Inbox: {probe['reports']}")
                port.advance(5_000_000)
                if not (r.get(RCC_APB2ENR,0)&(1<<18)):
                    raise RuntimeError("Inbox PWM did not resume after RAM module returned")

                link.virtual_key("SIDE1")
                port.advance(8_000_000)
                assert r.get(RCC_APB2ENR,0)&(1<<18)==0, "Manual LIGHT failed to release TIM17"
                assert r.get(TIM17,0)==0, "Manual LIGHT failed to stop timer"
                assert (r.get(GPIOB,0)>>14)&3==1, "PB7 not returned to GPIO"
                assert (r.get(GPIOB+0x20,0)>>28)&15==0, "PB7 AF not restored"
                assert board.gpio_odr["B"] & (1<<7), "Manual light not on"
                port.advance(15_000_000)
                assert not (r.get(RCC_APB2ENR,0)&(1<<18)), "TIM17 reacquired over manual LIGHT"
                link.virtual_key("SIDE1")
                port.advance(8_000_000)
                assert r.get(RCC_APB2ENR,0)&(1<<18), "Breathing not resumed after manual off"
                assert (r.get(GPIOB,0)>>14)&3==2
                if link.status()["transmitting"]:
                    raise RuntimeError("Unexpected RF keyed by LED")

                # The native Inbox remains accessible; physical local ACK
                # must stop hardware PWM and turn manual-off LED dark.
                for key in ("MENU","DOWN","DOWN","MENU"):
                    link.virtual_key(key)
                    port.advance(7_000_000)
                def physical(key):
                    board.press_key(key,True)
                    port.advance(3_000_000)
                    board.press_key(key,False)
                    port.advance(8_000_000)
                physical("MENU")
                if r.get(RCC_APB2ENR,0)&(1<<18):
                    raise RuntimeError("ACK did not shut down hardware PWM")
                if (r.get(GPIOB,0)>>14)&3!=1:
                    raise RuntimeError("ACK did not restore GPIO mode")
                physical("#")
                physical("EXIT")
                physical("EXIT")
                assert not link.status()["transmitting"]
                assert not board.fault and not board.powered_off
                assert board.flash_data==spi, "SPI changed during LED test"
                return {
                    "passed":True,"flash_margin":linked["flash_free"],
                    "timer":"TIM17_CH1N","gpio":"PB7_AF2",
                    "clock_divider":96,"period_ticks":1000,
                    "first_duty":first,"later_duty":second,
                    "continuous_timer_without_irq_dma":True,
                    "manual_on_released_timer":True,
                    "resumed_after_manual_off":True,
                    "ack_stopped_timer":True,
                    "lcd_rf_spi_untouched":True,
                    "no_physical_hardware":True,
                    "sha256":hashlib.sha256(image.read_bytes()).hexdigest()
                }
            finally:
                k6_install.time=original

if __name__=="__main__":
    if len(sys.argv)!=3:raise SystemExit("usage: k6_inbox_tim17_pwm_fullboard.py IMAGE ELF")
    print(json.dumps(exercise(Path(sys.argv[1]),Path(sys.argv[2])),indent=2))
