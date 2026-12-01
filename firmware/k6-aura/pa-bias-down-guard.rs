//! Bench-only, no_std pure policy. This file is included in generated Aura
//! only with K6_PA_BIAS_BENCH=1. No arbitrary 6-bit REG36 gain access.
//!
//! Initial hardware envelope qualification is restricted to FD6818B 0x4829,
//! 446 MHz, API3's independently watchdog-bounded low-power TX, and REG19's
//! *single* downward step 0x1041 -> 0x1040 / return to baseline 0x1041.
//! 0x1041 is the known B-chip init *source*, not measured calibration.
//! This guard alone does NOT establish safe power/duty, module authenticity,
//! spectrum or the independent original RF stage response.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct BiasStep {
    pub original: u16,
    pub requested: u16,
    pub observed: u16,
    pub driver: u16,
    pub tx_state: u16,
    pub tx_live: bool,
    pub lab_owner: bool,
    pub elapsed_ms: u32,
    pub rx_hz: u32,
}

impl BiasStep {
    #[inline]
    pub fn allowed(self) -> bool {
        self.lab_owner
            && self.tx_live
            && self.rx_hz == 446_000_000
            && self.elapsed_ms < 1_500
            && self.original == 0x1041 // captured stock B-chip *low bias*
            && (self.observed & 0xfff0) == (self.original & 0xfff0)
            && (self.requested & 0xfff0) == (self.original & 0xfff0)
            && (self.observed & 0xf) <= (self.original & 0xf)
            && (self.requested & 0xf) <= (self.original & 0xf)
            && (self.driver & 0x3f) == 0x22 // stock UHF fixed PA gain
            && (self.driver & 0x40) == 0 // reserved bit
            && (self.tx_state & 0x2) != 0 // TX is enabled
    }
}
