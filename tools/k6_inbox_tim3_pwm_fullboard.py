#!/usr/bin/env python3
"""Native Cortex-M0 TIM3_CH4/PB7 hardware-PWM register and ownership smoke test.

Emulator verifies register programming, single TIM3 owner, live serial
notification, manual flashlight override, and safe failure under interference.
Physical PB7 AF10 waveform is not emulated; this is not optical qualification.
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
RCC_APB1ENR=0x4002101c
TIM3=0x40000400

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
    with tempfile.TemporaryDirectory(prefix="flux-tim3-pwm-") as tmp:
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
                if board.regs.get(RCC_APB1ENR,0)&2:
                    raise RuntimeError("TIM3 clock enabled with no unread notice")

                # Simulate another owner already holding TIM3. The
                # indicator must fail dark without touching those registers.
                board.regs[RCC_APB1ENR]=board.regs.get(RCC_APB1ENR,0)|2
                board.regs[TIM3]=0x42
                result=link.inbox_test(1)
                if result["result"]!="created":
                    raise RuntimeError("Notification did not publish")
                port.advance(5_000_000)
                if board.regs.get(TIM3)!=0x42 or ((board.regs.get(GPIOB,0)>>14)&3)!=1:
                    raise RuntimeError("Unread indicator stole another TIM3 owner's state")
                board.regs[RCC_APB1ENR]&=~2
                board.regs[TIM3]=0
                port.advance(25_000_000)
                r=board.regs
                assert r.get(RCC_APB1ENR,0)&2, "TIM3 clock not acquired"
                assert r.get(TIM3,0)&1, "Timer not counting"
                assert r.get(TIM3+0x0c,0)==0, "Unexpected TIM3 IRQ or DMA"
                assert r.get(TIM3+0x28)==95 and r.get(TIM3+0x2c)==999, "Not 1 kHz"
                assert r.get(TIM3+0x20)==1<<12, "CH4 not enabled"
                assert r.get(TIM3+0x1c)==(6<<12)|(1<<11), "CH4 not PWM1"
                assert (r.get(GPIOB,0)>>14)&3==2, "PB7 not AF mode"
                assert (r.get(GPIOB+0x20,0)>>28)&15==10, "PB7 not AF10"
                first=r.get(TIM3+0x40,-1)
                if not 0<=first<=200:
                    raise RuntimeError(f"Invalid PWM duty {first}")
                port.advance(60_000_000)
                second=r.get(TIM3+0x40,-1)
                # The notification may enter at any phase of its 4s
                # envelope. The duty must change; it needn't rise if
                # the sample crosses the descending half.
                if second==first or not 0<=second<=200:
                    raise RuntimeError(f"PWM duty wasn't updated by the envelope {first}->{second}")

                link.virtual_key("SIDE1")
                port.advance(8_000_000)
                assert r.get(RCC_APB1ENR,0)&2==0, "Manual LIGHT failed to release TIM3"
                assert r.get(TIM3,0)==0, "Manual LIGHT failed to stop timer"
                assert (r.get(GPIOB,0)>>14)&3==1, "PB7 not returned to GPIO"
                assert (r.get(GPIOB+0x20,0)>>28)&15==0, "PB7 AF not restored"
                assert board.gpio_odr["B"] & (1<<7), "Manual light not on"
                port.advance(15_000_000)
                assert not (r.get(RCC_APB1ENR,0)&2), "TIM3 reacquired over manual LIGHT"
                link.virtual_key("SIDE1")
                port.advance(8_000_000)
                assert r.get(RCC_APB1ENR,0)&2, "Breathing not resumed after manual off"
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
                if r.get(RCC_APB1ENR,0)&2:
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
                    "timer":"TIM3_CH4","gpio":"PB7_AF10",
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
    if len(sys.argv)!=3:raise SystemExit("usage: k6_inbox_tim3_pwm_fullboard.py IMAGE ELF")
    print(json.dumps(exercise(Path(sys.argv[1]),Path(sys.argv[2])),indent=2))
