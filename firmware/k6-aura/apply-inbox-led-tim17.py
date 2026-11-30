#!/usr/bin/env python3
"""Opt-in K6 Inbox TIM17_CH1N hardware PWM (PB7 AF2) generated-host overlay.

Do not add a second GPIO/PWM writer, timer ISR, DMA mapping or TX changes.
Requires native Inbox and existing resident unread read-only accessor.
This is intentionally separate from the cooperative software PWM experiment.
"""
from __future__ import annotations
from pathlib import Path
import sys

DEVICE_FIELDS = """    // K6_INBOX_TIM17_PWM_BEGIN: GPIOB PB7 uses TIM17_CH1N AF2.
    #[cfg(k6_inbox_tim17_pwm)]
    tim17_owned: bool,
    #[cfg(k6_inbox_tim17_pwm)]
    saved_pb7_af: u8,
    #[cfg(k6_inbox_tim17_pwm)]
    phase_ticks: u16,
    #[cfg(k6_inbox_tim17_pwm)]
    last_tick: u16,
"""
INIT = """            #[cfg(k6_inbox_tim17_pwm)]
            tim17_owned: false,
            #[cfg(k6_inbox_tim17_pwm)]
            saved_pb7_af: 0,
            #[cfg(k6_inbox_tim17_pwm)]
            phase_ticks: 0,
            #[cfg(k6_inbox_tim17_pwm)]
            last_tick: crate::hal::uptime::now(),
"""
HELPERS = """    // K6_INBOX_TIM17_PWM_BEGIN
    #[cfg(k6_inbox_tim17_pwm)]
    fn led_rd(addr: u32) -> u32 {
        unsafe { core::ptr::read_volatile(addr as *const u32) }
    }
    #[cfg(k6_inbox_tim17_pwm)]
    fn led_wr(addr: u32, value: u32) {
        unsafe { core::ptr::write_volatile(addr as *mut u32, value) }
    }

    #[cfg(k6_inbox_tim17_pwm)]
    fn led_pwm_stop(&mut self) {
        if !self.tim17_owned { return; }
        const RCC_APB2ENR: u32 = 0x4002_1018;
        const TIM17: u32 = 0x4001_4800;
        // First remove the alternate function from PB7. The output latch is
        // already set to the owner's manual on/off state.
        let mode = self.gpiob.moder().read().bits();
        self.gpiob.moder().write(|w| unsafe {
            w.bits((mode & !(3 << 14)) | (1 << 14))
        });
        let af = self.gpiob.afrl().read().bits();
        self.gpiob.afrl().write(|w| unsafe {
            w.bits((af & !(15 << 28)) | ((self.saved_pb7_af as u32) << 28))
        });
        Self::led_wr(TIM17, 0);               // CEN off
        Self::led_wr(TIM17 + 0x0c, 0);        // interrupts/DMA disabled
        Self::led_wr(TIM17 + 0x20, 0);        // CH1N disabled
        Self::led_wr(TIM17 + 0x44, 0);        // MOE off
        let en = Self::led_rd(RCC_APB2ENR);
        Self::led_wr(RCC_APB2ENR, en & !(1 << 18));
        self.tim17_owned = false;
        crate::board::set_flashlight_led(self.gpiob, self.on);
    }

    #[cfg(k6_inbox_tim17_pwm)]
    fn led_pwm_start(&mut self) -> bool {
        if self.tim17_owned { return true; }
        const RCC_APB2ENR: u32 = 0x4002_1018;
        const TIM17: u32 = 0x4001_4800;
        // Fail closed: TIM17 is never borrowed if some other owner has
        // already enabled its clock. Do not touch its peripheral state.
        let en = Self::led_rd(RCC_APB2ENR);
        if en & (1 << 18) != 0 { return false; }
        let af = self.gpiob.afrl().read().bits();
        let mode = self.gpiob.moder().read().bits();
        if (mode >> 14) & 3 != 1 { return false; }
        self.saved_pb7_af = ((af >> 28) & 15) as u8;
        crate::board::set_flashlight_led(self.gpiob, false);
        Self::led_wr(RCC_APB2ENR, en | (1 << 18));
        // Reset only our idle timer after the ownership check.
        const RCC_APB2RSTR: u32 = 0x4002_100C;
        let rst = Self::led_rd(RCC_APB2RSTR);
        Self::led_wr(RCC_APB2RSTR, rst | (1 << 18));
        Self::led_wr(RCC_APB2RSTR, rst);
        Self::led_wr(TIM17, 0);
        Self::led_wr(TIM17 + 0x0c, 0);       // no interrupts or DMA
        Self::led_wr(TIM17 + 0x28, 95);      // 96MHz/96 -> 1MHz
        Self::led_wr(TIM17 + 0x2c, 999);     // 1kHz period
        Self::led_wr(TIM17 + 0x34, 0);       // start dark
        Self::led_wr(TIM17 + 0x18, (6 << 4) | (1 << 3)); // CH1N PWM1, preload
        Self::led_wr(TIM17 + 0x20, 1 << 2); // CH1NE complementary output
        Self::led_wr(TIM17 + 0x44, 1 << 15); // BDTR.MOE
        Self::led_wr(TIM17 + 0x14, 1);       // UG loads shadow registers
        Self::led_wr(TIM17, 1 << 7 | 1);     // ARPE + CEN
        self.gpiob.afrl().write(|w| unsafe {
            w.bits((af & !(15 << 28)) | (2 << 28)) // PB7 AF2 TIM17_CH1N
        });
        self.gpiob.moder().write(|w| unsafe {
            w.bits((mode & !(3 << 14)) | (2 << 14))
        });
        self.tim17_owned = true;
        true
    }

    /// Keep the 1kHz PWM running in TIM17 even during LCD/serial/foreground
    /// work. Only a small CCR1 envelope update occurs in the idle loop.
    #[cfg(k6_inbox_tim17_pwm)]
    pub fn notification_idle_delay(
        &mut self, syst: &mut cortex_m::peripheral::SYST, unread: bool
    ) {
        let now = crate::hal::uptime::now(); // TIM14 100us counter
        let elapsed = now.wrapping_sub(self.last_tick) as u32;
        self.last_tick = now;
        if self.on || !unread {
            self.led_pwm_stop();
            if !unread { self.phase_ticks = 0; }
            crate::hal::delay::ms(syst, 10);
            return;
        }
        if self.led_pwm_start() {
            let phase = (self.phase_ticks as u32 + elapsed) % 40_000;
            self.phase_ticks = phase as u16;
            let ms = phase / 10;
            let ramp = if ms <= 2000 { ms } else { 4000 - ms };
            let step = ramp / 50;
            let duty = (step * step) / 8;     // 0..200 / 1000 (20% peak)
            Self::led_wr(0x4001_4834, duty); // TIM17 CCR1
        }
        crate::hal::delay::ms(syst, 10);
    }

    /// Yield TIM17 before any installed module gets control: several optional
    /// RF/capture modules may legitimately use TIM17. Owner releases PB7 AF2
    /// and clock before module starts; it reacquires after module return.
    #[cfg(k6_inbox_tim17_pwm)]
    pub fn notification_release_for_module(&mut self) {
        self.led_pwm_stop();
    }

"""
TOGGLE = """    #[cfg(k6_inbox_tim17_pwm)]
    pub fn toggle(&mut self) {
        self.led_pwm_stop();
        self.on = !self.on;
        crate::board::set_flashlight_led(self.gpiob, self.on);
    }
    #[cfg(not(k6_inbox_tim17_pwm))]
"""
APP = """    // K6_INBOX_TIM17_PWM_BEGIN
    #[cfg(k6_inbox_tim17_pwm)]
    pub fn notification_led_idle(&mut self, syst: &mut SYST, unread: bool) {
        self.flashlight.notification_idle_delay(syst, unread);
    }

    #[cfg(k6_inbox_tim17_pwm)]
    pub fn notification_led_release_for_module(&mut self) {
        self.flashlight.notification_release_for_module();
    }

"""
MAIN = """        // K6_INBOX_TIM17_PWM_BEGIN: hardware PWM PB7 AF2/TIM17_CH1N.
        #[cfg(k6_inbox_tim17_pwm)]
        {
            let unread = shared_probe_ready
                && !app.is_transmitting() && !app.cw_key_down()
                && !app.power_save_is_asleep()
                && unsafe { k6_shared_vfo_unread() != 0 };
            app.notification_led_idle(&mut cp.SYST, unread);
        }
"""
PAGER = """    // K6_INBOX_TIM17_PWM_BEGIN: never let a module inherit TIM17 or PB7 AF2.
    #[cfg(k6_inbox_tim17_pwm)]
    app.notification_led_release_for_module();
"""

# Preserve known v1 overlays in reused generated Aura checkouts, upgrading
# exactly one complete installation rather than reinserting/duplicating it.
LEGACY_DEVICE_FIELDS=DEVICE_FIELDS
LEGACY_INIT=INIT
LEGACY_HELPERS=HELPERS
LEGACY_APP=APP
LEGACY_MAIN=MAIN

DEVICE_FIELDS=DEVICE_FIELDS.replace(
    "    last_tick: u16,\n",
    "    last_tick: u16,\n    #[cfg(k6_inbox_tim17_pwm)]\n    last_pattern: u8,\n")
INIT=INIT.replace(
    "            last_tick: crate::hal::uptime::now(),\n",
    "            last_tick: crate::hal::uptime::now(),\n"
    "            #[cfg(k6_inbox_tim17_pwm)]\n            last_pattern: 0,\n")
HELPERS=HELPERS.replace(
    "        &mut self, syst: &mut cortex_m::peripheral::SYST, unread: bool\n",
    "        &mut self, syst: &mut cortex_m::peripheral::SYST, pattern: u8\n")
HELPERS=HELPERS.replace(
    "        self.last_tick = now;\n        if self.on || !unread {\n"
    "            self.led_pwm_stop();\n            if !unread { self.phase_ticks = 0; }",
    "        self.last_tick = now;\n"
    "        if self.last_pattern != pattern {\n"
    "            self.last_pattern = pattern;\n"
    "            self.phase_ticks = 0;\n"
    "        }\n"
    "        if self.on || pattern == 0 {\n"
    "            self.led_pwm_stop();\n            if pattern == 0 { self.phase_ticks = 0; }")
HELPERS=HELPERS.replace(
    """            let ms = phase / 10;
            let ramp = if ms <= 2000 { ms } else { 4000 - ms };
            let step = ramp / 50;
            let duty = (step * step) / 8;     // 0..200 / 1000 (20% peak)
            Self::led_wr(0x4001_4834, duty); // TIM17 CCR1""",
    """            let ms = phase / 10;
            // Policy-selected envelope; TIM17 remains the only PB7 writer.
            // 1: familiar quadratic breathe; 2: double pulse (warnings);
            // 3: rapid repeating pulse (errors). 400/1000 max duty.
            let duty = match pattern {
                1 => {
                    let ramp = if ms <= 2000 { ms } else { 4000 - ms };
                    let step = ramp / 50;
                    (step * step) / 8
                }
                2 => if ms < 140 || (280..420).contains(&ms) { 300 } else { 0 },
                3 => if ms % 260 < 120 { 400 } else { 0 },
                _ => 0,
            };
            Self::led_wr(0x4001_4834, duty); // TIM17 CCR1""")
APP=APP.replace(
    "syst: &mut SYST, unread: bool)",
    "syst: &mut SYST, pattern: u8)").replace(
    "notification_idle_delay(syst, unread)",
    "notification_idle_delay(syst, pattern)")
MAIN=MAIN.replace(
    """            let unread = shared_probe_ready
                && !app.is_transmitting() && !app.cw_key_down()
                && !app.power_save_is_asleep()
                && unsafe { k6_shared_vfo_unread() != 0 };
            app.notification_led_idle(&mut cp.SYST, unread);""",
    """            unsafe extern "C" { fn k6_shared_notification_led() -> u32; }
            let pattern = if shared_probe_ready
                && !app.is_transmitting() && !app.cw_key_down()
                && !app.power_save_is_asleep() {
                unsafe { k6_shared_notification_led() as u8 }
            } else { 0 };
            app.notification_led_idle(&mut cp.SYST, pattern);""")

LEGACY_MIGRATIONS = {
    DEVICE_FIELDS+"    on: bool,\n":
        LEGACY_DEVICE_FIELDS+"    on: bool,\n",
    "            on: false,\n"+INIT:
        "            on: false,\n"+LEGACY_INIT,
    HELPERS+TOGGLE+"    pub fn toggle(&mut self) {":
        LEGACY_HELPERS+TOGGLE+"    pub fn toggle(&mut self) {",
    APP+"    pub fn poll_backlight(":
        LEGACY_APP+"    pub fn poll_backlight(",
    MAIN+"        #[cfg(not(k6_inbox_tim17_pwm))]\n"
         "        delay::ms(&mut cp.SYST, 10);\n    }\n}\n":
        LEGACY_MAIN+"        #[cfg(not(k6_inbox_tim17_pwm))]\n"
         "        delay::ms(&mut cp.SYST, 10);\n    }\n}\n",
}

def replace_one(file:Path, old:str, new:str):
    data=file.read_text()
    # The normal generated Aura checkout is reused. The *entire* known
    # replacement is the idempotence proof; partial or duplicated patches
    # must not be accepted or silently inserted a second time.
    if new in data:
        if data.count(new) != 1:
            raise ValueError(f"Duplicated TIM17 overlay in {file}")
        return
    legacy=LEGACY_MIGRATIONS.get(new)
    if legacy is not None and data.count(legacy)==1:
        file.write_text(data.replace(legacy,new,1))
        return
    if data.count(old) != 1:
        raise ValueError(f"Unexpected overlay anchor in {file}: {old[:55]!r} ({data.count(old)})")
    file.write_text(data.replace(old,new,1))

def apply(work:Path):
    if work.name != "aura-fd6818b-port" or work.parent.name != "build":
        raise ValueError("Refusing non-generated Aura host")
    work=work.resolve()
    device=work/"src/device/flashlight.rs"
    app=work/"src/app/mod.rs"
    main=work/"src/main.rs"
    pager=work/"src/app/pager.rs"
    for p in (device,app,main,pager):
        if not p.is_file():raise ValueError(f"Missing {p}")
    if "k6_shared_probe_init()" not in main.read_text() or "pub(crate) inbox_index:" not in app.read_text():
        raise ValueError("Native resident Inbox required")
    if 'gpiob.bsrr().write(|w| w.bs7().set_bit())' not in (work/"src/board/leds.rs").read_text():
        raise ValueError("PB7 mapping unexpectedly changed")
    replace_one(device, "    on: bool,\n",DEVICE_FIELDS+"    on: bool,\n")
    replace_one(device, "            on: false,\n", "            on: false,\n"+INIT)
    replace_one(device,"    pub fn toggle(&mut self) {",HELPERS+TOGGLE+"    pub fn toggle(&mut self) {")
    replace_one(app,"    pub fn poll_backlight(", APP+"    pub fn poll_backlight(")
    replace_one(pager, "    let st = unsafe { &*ffi::km_status() };\n    let at =",
                PAGER+"    let st = unsafe { &*ffi::km_status() };\n    let at =")
    if 'fn k6_shared_vfo_unread() -> u32;' not in main.read_text():
        replace_one(main, "        fn k6_shared_probe_packet_failure() -> i32;\n",
                    "        fn k6_shared_probe_packet_failure() -> i32;\n"
                    "        #[cfg(k6_inbox_tim17_pwm)]\n"
                    "        fn k6_shared_vfo_unread() -> u32;\n")
    replace_one(main,
        "        delay::ms(&mut cp.SYST, 10);\n    }\n}\n",
        MAIN+"        #[cfg(not(k6_inbox_tim17_pwm))]\n"
        "        delay::ms(&mut cp.SYST, 10);\n    }\n}\n")
    print("Installed opt-in TIM17_CH1N AF2 PB7 autonomous PWM; no ISR/remap/DMA")

if __name__=="__main__":
    if len(sys.argv)!=2:raise SystemExit("usage: apply-inbox-led-hwpwm.py GENERATED_AURA_DIR")
    apply(Path(sys.argv[1]))
