//! Minimal original-FD6818 K6 receive-only bring-up.
//!
//! A stand-alone application substituted for Aura's stock main.rs during an
//! isolated build. Uses the exact pinned original Aura RF driver, but DOES
//! NOT COMPILE Aura's application, TX/PTT, external NOR, first-boot format,
//! flash-writer, keypad or FM/SSTV code. No RF TX commands are issued.
//!
//! Serial telemetry, LCD status and receiver only; no input or storage.
 //! Static tuner choice is deliberate until physical board validation.
#![no_std]
#![no_main]
#![allow(dead_code)]

#[path="board/rf.rs"]
pub mod original_rf_pins;
#[path="board/power.rs"]
pub mod original_power_pins;
#[path="board/serial.rs"]
pub mod original_uart_pins;
#[path="board/lcd.rs"]
pub mod original_lcd_pins;
#[path="hal/spi.rs"]
pub mod original_spi;
#[path="hal/hal_shim.rs"]
pub mod original_hal_shim;
#[path="drivers/display_spec.rs"]
pub mod original_display_spec;
mod board {
    pub use crate::original_rf_pins::*;
    pub use crate::original_power_pins::*;
    pub use crate::original_uart_pins::*;
    pub use crate::original_lcd_pins::*;
}
#[path="hal/clock.rs"]
pub mod original_clock;
#[path="hal/delay.rs"]
pub mod original_delay;
mod hal {
    pub use crate::original_clock as clock;
    pub use crate::original_delay as delay;
    pub use crate::original_spi as spi;
    pub use crate::original_hal_shim as hal_shim;
}
#[path="drivers/fd6818.rs"]
mod fd6818;
use embedded_graphics::{
    mono_font::{ascii::{FONT_6X10, FONT_5X8}, MonoTextStyle},
    pixelcolor::BinaryColor,
    prelude::*,
    primitives::{PrimitiveStyle, Rectangle},
    text::Text,
};
use hal::hal_shim::{ClosurePin, SystDelay};
use hal::spi::{SpiBus, ClockMode};
use original_display_spec::Sc5260Spec;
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
    let gpioc = unsafe { &*kd32f328_pac::Gpioc::ptr() };
    let gpiof = unsafe { &*kd32f328_pac::Gpiof::ptr() };
    let spi2 = unsafe { &*kd32f328_pac::Spi2::ptr() };
    let usart = unsafe { &*kd32f328_pac::Usart1::ptr() };
    hal::clock::setup_pll(rcc, flash);
    hal::clock::enable_peripheral_clocks(rcc);
    board::init_power_pins(gpioa);
    board::init_debug_uart_tx_pin(gpioa);
    let mut serial = Serial::new(usart);
    writeln!(serial, "FLUX K6 FD6818 RX LCD").ok();

    // The known original-FD6818 Aura screen path; leaves NOR SPI1
    // uninitialized. Backlight is enabled independently of LCD controller.
    board::init_lcd_control_pins(gpiob, gpioc);
    board::init_lcd_spi_pins(gpiob);
    board::init_lcd_backlight_pin(gpiof);
    board::set_lcd_cs(gpiob, true);
    board::set_lcd_backlight(gpiof, true);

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

    let spi_bus = SpiBus::new(spi2, ClockMode::Mode3, 8);
    let cs_pin = ClosurePin(|high| board::set_lcd_cs(gpiob, high));
    let dc_pin = ClosurePin(|high| board::set_lcd_dc(gpioc, high));
    let mut rst_pin = ClosurePin(|high| board::set_lcd_reset(gpiob, high));
    let spi_dev = embedded_hal_bus::spi::ExclusiveDevice::new_no_delay(spi_bus, cs_pin)
        .unwrap_or_else(|_| unreachable!());
    let di = display_interface_spi::SPIInterface::new(spi_dev, dc_pin);
    let mut page_buf: st7565::GraphicsPageBuffer<128, 8> =
        st7565::GraphicsPageBuffer::new();
    let mut lcd = st7565::ST7565::new(di, Sc5260Spec)
        .into_graphics_mode(&mut page_buf);
    { let mut reset_delay = SystDelay(&mut cp.SYST);
      lcd.reset(&mut rst_pin, &mut reset_delay).ok();
    }
    lcd.flush().ok();
    lcd.set_display_on(true).ok();
    writeln!(serial, "LCD INIT").ok();
    lcd.clear(BinaryColor::Off).ok();
    let headline = MonoTextStyle::new(&FONT_6X10, BinaryColor::On);
    let small = MonoTextStyle::new(&FONT_5X8, BinaryColor::On);
    Text::new("FLUX RADIO", Point::new(3, 12), headline).draw(&mut lcd).ok();
    Text::new("K6  FD6818 / RX", Point::new(3, 23), small).draw(&mut lcd).ok();
    Text::new("162.550 MHz  FM", Point::new(3, 36), headline).draw(&mut lcd).ok();
    Text::new("RX ONLY - NO TX", Point::new(3, 62), small).draw(&mut lcd).ok();
    lcd.flush().ok();
    writeln!(serial, "LCD DRAW INITIAL").ok();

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
        // Only refresh the small meter area: avoid unnecessary SPI traffic.
        Rectangle::new(Point::new(2, 39), Size::new(124, 13))
            .into_styled(PrimitiveStyle::with_fill(BinaryColor::Off))
            .draw(&mut lcd).ok();
        Rectangle::new(Point::new(4, 42), Size::new(
                ((dbm + 120).clamp(0, 75) as u32).max(1), 7))
            .into_styled(PrimitiveStyle::with_fill(BinaryColor::On))
            .draw(&mut lcd).ok();
        lcd.flush().ok();
        // Preserve a bootloader-started independent watchdog without touching
        // its prescaler or turning it on. Same K6 base kick sequence.
        unsafe { core::ptr::write_volatile(0x40003000 as *mut u32, 0xAAAA); }
        hal::delay::ms(&mut cp.SYST, 200);
    }
}
