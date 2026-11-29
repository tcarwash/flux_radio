#!/usr/bin/env python3
"""Opt-in white flashlight (GPIOB PB7) Inbox breathing; no extra timer or IRQ.

This is a generated-Aura-source overlay only. The host owns the one LED
writer; manual flashlight stays steady and overrides a RAM-only unread
notification. The normal program's existing 10ms idle delay is replaced by
ten bounded 1ms PWM periods (~1 kHz) when unread. No TIM17/TIM14 stealing,
DMA, other GPIOs, TX LED changes, or SPI writes.
"""
from __future__ import annotations
from pathlib import Path
import sys

TAG = "K6_INBOX_LED_BREATHE_BEGIN"

DEVICE = '''    // K6_INBOX_LED_BREATHE_BEGIN: only GPIOB PB7, never LCD PF7 or RF LEDs.
    #[cfg(k6_inbox_led_breathe)]
    phase_ticks: u16,
    #[cfg(k6_inbox_led_breathe)]
    last_tick: u16,
'''

INIT = '''            #[cfg(k6_inbox_led_breathe)]
            phase_ticks: 0,
            #[cfg(k6_inbox_led_breathe)]
            last_tick: crate::hal::uptime::now(),
'''

POLL = '''    // One owner for the manual flashlight and the notification animation.
    // The normal idle loop already delays 10ms; PWM is generated solely
    // during that interval, so there is no new interrupt/timer ownership.
    #[cfg(k6_inbox_led_breathe)]
    pub fn notification_idle_delay(&mut self, syst: &mut cortex_m::peripheral::SYST,
                                   unread: bool) {
        let now = crate::hal::uptime::now(); // TIM14, 100us ticks
        let elapsed = now.wrapping_sub(self.last_tick) as u32;
        self.last_tick = now;

        // User's LIGHT setting always wins, even while the inbox is unread.
        if self.on {
            crate::hal::delay::ms(syst, 10);
            return;
        }
        if !unread {
            self.phase_ticks = 0;
            board::set_flashlight_led(self.gpiob, false);
            crate::hal::delay::ms(syst, 10);
            return;
        }

        // Four seconds, symmetric two-second quadratic rise/fall.
        // We sample phase from uptime, so foreground work doesn't change
        // the nominal rate. TIM14 may wrap during long module operations;
        // wrapping_sub remains bounded and no static timer resource is held.
        let mut phase = self.phase_ticks as u32 + elapsed;
        if phase >= 40_000 { phase -= 40_000; }
        if phase >= 40_000 { phase -= 40_000; }
        self.phase_ticks = phase as u16;

        let ms = phase / 10;
        let ramp = if ms <= 2000 { ms } else { 4000 - ms };
        let step = ramp / 50;               // 0..40, 50ms envelope steps
        let on_us = (step * step) / 8;     // 0..200us per 1000us = max 20%
        for _ in 0..10 {
            if on_us > 0 {
                board::set_flashlight_led(self.gpiob, true);
                crate::hal::delay::us(syst, on_us);
                board::set_flashlight_led(self.gpiob, false);
            }
            crate::hal::delay::us(syst, 1000 - on_us);
        }
        // Leave PB7 low for any long blocking work in the next loop.
        board::set_flashlight_led(self.gpiob, false);
    }

'''

APP = '''    // K6_INBOX_LED_BREATHE_BEGIN
    #[cfg(k6_inbox_led_breathe)]
    pub fn notification_led_idle(&mut self, syst: &mut SYST, unread: bool) {
        self.flashlight.notification_idle_delay(syst, unread);
    }

'''

MAIN = '''        // K6_INBOX_LED_BREATHE_BEGIN: breathe on PB7 only while unread.
        // The normal 10ms idle interval supplies ten ~1kHz PWM periods.
        // Manual LIGHT always overrides, and RF/TX paths are untouched.
        #[cfg(k6_inbox_led_breathe)]
        {
            let unread = shared_probe_ready
                && !app.is_transmitting() && !app.cw_key_down()
                && !app.power_save_is_asleep()
                && unsafe { k6_shared_vfo_unread() != 0 };
            app.notification_led_idle(&mut cp.SYST, unread);
        }
        #[cfg(not(k6_inbox_led_breathe))]
        delay::ms(&mut cp.SYST, 10);
'''

def install(path: Path, anchor: str, insertion: str):
    old = path.read_text()
    if old.count(TAG) == 1 and insertion in old:
        return
    if TAG in old or old.count(anchor) != 1:
        raise ValueError(f"Unsafe LED overlay anchor: {path} x{old.count(anchor)}")
    path.write_text(old.replace(anchor, insertion + anchor, 1))


def apply(work: Path):
    if work.name != "aura-fd6818b-port" or work.parent.name != "build":
        raise ValueError("Refusing non-generated Aura source")
    work = work.resolve()
    device = work / "src/device/flashlight.rs"
    app = work / "src/app/mod.rs"
    main = work / "src/main.rs"
    for p in (device, app, main):
        if not p.is_file():
            raise ValueError(f"Missing source {p}")
    if "k6_shared_probe_init()" not in main.read_text():
        raise ValueError("Breathing requires native resident Inbox")
    if "pub(crate) inbox_index:" not in app.read_text():
        raise ValueError("Breathing requires native Inbox host")
    if 'gpiob.bsrr().write(|w| w.bs7().set_bit())' not in (work / "src/board/leds.rs").read_text():
        raise ValueError("White flashlight PB7 pin mapping changed")
    if 'PF7' not in (work / "src/board/lcd.rs").read_text():
        raise ValueError("LCD backlight mapping changed")

    # This source has two struct fields, not the runtime draw-mode
    # output. Keep the generated code guarded by the opt-in cfg.
    install(device, '    on: bool,\n', DEVICE)
    device_text = device.read_text()
    if device_text.count("        Flashlight {") != 1:
        raise ValueError("Unexpected flashlight constructor")
    if INIT not in device_text:
        device.write_text(device_text.replace("            on: false,\n",
                                              "            on: false,\n"+INIT, 1))
    device_text = device.read_text()
    if POLL not in device_text:
        if device_text.count("    pub fn toggle(&mut self)") != 1:
            raise ValueError("Missing manual light toggle")
        device.write_text(device_text.replace("    pub fn toggle(&mut self)",POLL+"    pub fn toggle(&mut self)",1))
    install(app, "    pub fn poll_backlight(", APP)
    # Add a direct C read-only status symbol, exported by the *same*
    # resident C notification owner already used by the VFO badge.
    main_text = main.read_text()
    if 'fn k6_shared_vfo_unread() -> u32;' not in main_text:
        anchor = "        fn k6_shared_probe_packet_failure() -> i32;\n"
        if main_text.count(anchor)!=1:raise ValueError("Resident FFI anchor missing")
        main.write_text(main_text.replace(anchor,anchor+
            "        #[cfg(k6_inbox_led_breathe)]\n"
            "        fn k6_shared_vfo_unread() -> u32;\n",1))
    main_text = main.read_text()
    anchor = "        delay::ms(&mut cp.SYST, 10);\n    }\n}\n"
    if MAIN not in main_text:
        if main_text.count(anchor)!=1:raise ValueError("Main-loop idle delay changed")
        main.write_text(main_text.replace(anchor, MAIN+"    }\n}\n",1))
    print("Installed native Inbox cooperative PB7 breathing overlay; manual LIGHT priority")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply-inbox-led-breathe.py GENERATED_AURA_DIR")
    apply(Path(sys.argv[1]))
