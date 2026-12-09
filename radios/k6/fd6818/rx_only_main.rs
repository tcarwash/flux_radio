//! Minimal original-FD6818 K6 receive-only bring-up.
//!
//! A stand-alone application substituted for Aura's stock main.rs during an
//! isolated build. Uses the exact pinned original Aura RF driver, but DOES
//! NOT COMPILE Aura's application, TX/PTT, external NOR, first-boot format,
//! flash-writer, keypad or FM/SSTV code. No RF TX commands are issued.
//!
//! Only normal console UART and receive operations are available. Static
//! tuner choice is deliberate until physical board/panel/input validation.
#![no_std]
#![no_main]
#![allow(dead_code)]

#[path="board/rf.rs"]
pub mod original_rf_pins;
#[path="board/power.rs"]
pub mod original_power_pins;
#[path="board/serial.rs"]
pub mod original_uart_pins;
mod board {
    pub use crate::original_rf_pins::*;
    pub use crate::original_power_pins::*;
    pub use crate::original_uart_pins::*;
}
#[path="hal/clock.rs"]
pub mod original_clock;
#[path="hal/delay.rs"]
pub mod original_delay;
mod hal {
    pub use crate::original_clock as clock;
    pub use crate::original_delay as delay;
}
#[path="drivers/fd6818.rs"]
mod fd6818;
use core::ffi::c_void;
use core::fmt::{self, Write};
use cortex_m_rt::entry;
use kd32f328_pac::{Peripherals, usart1};
use panic_halt as _;
use fd6818::Fd6818;

const EXPECTED_CHIP: u16 = 0x4819;
const CENTER_HZ: u32 = 162_550_000;
const RSSI_BIAS_DB: i32 = 174;

#[repr(C)]
struct RxOps {
    ctx: *mut c_void,
    tune: extern "C" fn(*mut c_void, u32, u32),
    wait: extern "C" fn(*mut c_void, u32),
    rssi: extern "C" fn(*mut c_void) -> i32,
}
struct RxContext<'a, 'b> {
    radio: &'a mut Fd6818<'b>,
    syst: &'a mut cortex_m::peripheral::SYST,
}
extern "C" {
    fn flux_fd6818_measure(ops: *const RxOps, freq_hz: u32, settle_us: u32) -> i32;
}
extern "C" fn bridge_tune(opaque: *mut c_void, hz: u32, bw: u32) {
    let ctx = unsafe { &mut *(opaque as *mut RxContext<'_, '_>) };
    // Also enforce bounds on the driver side of the FFI boundary.
    if !(136_000_000..=174_000_000).contains(&hz) { return; }
    ctx.radio.set_wide_bandwidth(ctx.syst, bw != 0);
    ctx.radio.set_frequency_hz(ctx.syst, hz);
    ctx.radio.rx_on(ctx.syst);
}
extern "C" fn bridge_wait(opaque: *mut c_void, us: u32) {
    let ctx = unsafe { &mut *(opaque as *mut RxContext<'_, '_>) };
    hal::delay::us(ctx.syst, us.min(100_000));
}
extern "C" fn bridge_rssi(opaque: *mut c_void) -> i32 {
    let ctx = unsafe { &mut *(opaque as *mut RxContext<'_, '_>) };
    ctx.radio.get_rssi(ctx.syst) as i32 - RSSI_BIAS_DB
}


struct Serial<'a>(&'a usart1::RegisterBlock);
impl<'a> Serial<'a> {
    fn new(regs: &'a usart1::RegisterBlock) -> Self {
        // PCLK2 is 96 MHz, 16x oversampling.
        let raw = (hal::clock::SYSCLK_HZ + 57_600) / 115_200;
        regs.brr().write(|w| unsafe {
            w.div_mantissa().bits((raw >> 4) as u16);
            w.div_fraction().bits((raw & 15) as u8)
        });
        // TX-only USART: no RX IRQ/trampoline or bootloader ownership.
        regs.cr1().write(|w| w.te().set_bit().ue().set_bit());
        Self(regs)
    }
}
impl fmt::Write for Serial<'_> {
    fn write_str(&mut self, text: &str) -> fmt::Result {
        for b in text.bytes() {
            while self.0.isr().read().txe().bit_is_clear() {}
            self.0.tdr().write(|w| unsafe { w.tdr().bits(b as u16) });
        }
        Ok(())
    }
}

#[entry]
fn main() -> ! {
    let _dp = unsafe { Peripherals::steal() };
    let rcc = unsafe { &*kd32f328_pac::Rcc::ptr() };
    let flash = unsafe { &*kd32f328_pac::Flash::ptr() };
    let gpioa = unsafe { &*kd32f328_pac::Gpioa::ptr() };
    let gpiob = unsafe { &*kd32f328_pac::Gpiob::ptr() };
    let usart = unsafe { &*kd32f328_pac::Usart1::ptr() };
    hal::clock::setup_pll(rcc, flash);
    hal::clock::enable_peripheral_clocks(rcc);
    board::init_power_pins(gpioa);
    board::init_debug_uart_tx_pin(gpioa);
    let mut serial = Serial::new(usart);
    writeln!(serial, "FLUX K6 FD6818 RX ONLY").ok();

    board::init_fd6818_pins(gpiob);
    // Establish an explicit bus idle state. Some bootloaders leave SCN low.
    board::set_fd6818_scn(gpiob, true);
    board::set_fd6818_sck(gpiob, false);
    board::set_fd6818_sda(gpiob, false);
    board::init_rx_band_pins(gpioa);
    board::init_speaker_switch_pin(gpiob);
    board::set_speaker_switch(gpiob, false);
    board::set_rx_band_vhf(gpioa);

    let mut cp = cortex_m::Peripherals::take().unwrap();
    let mut radio = Fd6818::new(gpiob);
    hal::delay::us(&mut cp.SYST, 10);
    let id = radio.chip_id(&mut cp.SYST);
    writeln!(serial, "CHIP {:04X}", id).ok();
    if id != EXPECTED_CHIP {
        board::set_rx_band_off(gpioa);
        // Reject 4829 and unexpected chips without programming RF regs.
        loop { hal::delay::ms(&mut cp.SYST, 100); }
    }

    radio.init(&mut cp.SYST);
    radio.power_rx(&mut cp.SYST);
    radio.set_wide_bandwidth(&mut cp.SYST, true);
    radio.set_frequency_hz(&mut cp.SYST, CENTER_HZ);
    radio.rx_on(&mut cp.SYST);
    writeln!(serial, "RX START {}", CENTER_HZ).ok();

    loop {
        let mut ctx = RxContext { radio: &mut radio, syst: &mut cp.SYST };
        let ops = RxOps {
            ctx: (&mut ctx as *mut RxContext<'_, '_>).cast(),
            tune: bridge_tune, wait: bridge_wait, rssi: bridge_rssi,
        };
        let dbm = unsafe { flux_fd6818_measure(&ops, CENTER_HZ, 3_000) };
        writeln!(serial, "RX {} {}", CENTER_HZ, dbm).ok();
        // Preserve a bootloader-started independent watchdog without touching
        // its prescaler or turning it on. Same K6 base kick sequence.
        unsafe { core::ptr::write_volatile(0x40003000 as *mut u32, 0xAAAA); }
        hal::delay::ms(&mut cp.SYST, 200);
    }
}
