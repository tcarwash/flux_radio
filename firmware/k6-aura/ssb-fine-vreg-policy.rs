// K6B PA-off secondary-VREG field *first characterization*, never production.
// 0x22 = (padrv=4,vreg=2) known PA-off reference.
// 0x21 = (padrv=4,vreg=1) UNCHARACTERIZED direction, isolated test only.
// This tiny isolated policy REPLACES the regular 5-code SSB bench policy.
pub fn allowed(owner: bool, tx: bool, watchdog: bool, hz: u32, chip: u16,
               state: u16, bias: u16, current: u16, value: u16) -> bool {
    owner && tx && watchdog && hz == 446_000_000 && chip == 0x4829 &&
    state == 0xc1fa && bias == 0x1041 &&
    matches!(current, 0x22 | 0x21) && matches!(value, 0x22 | 0x21)
}
#[cfg(test)]
mod tests {
    use super::allowed;
    #[test]
    fn exhaustive_only_two_register_words() {
        for value in 0..=u16::MAX {
            let ok=allowed(true,true,true,446_000_000,0x4829,0xc1fa,0x1041,0x22,value);
            assert_eq!(ok, matches!(value,0x22|0x21));
        }
    }
    #[test]
    fn must_be_calibration_pa_off_and_owner() {
        for (owner,tx,watchdog,hz,chip,state,bias,current,value) in [
            (false,true,true,446_000_000,0x4829,0xc1fa,0x1041,0x22,0x21),
            (true,false,true,446_000_000,0x4829,0xc1fa,0x1041,0x22,0x21),
            (true,true,false,446_000_000,0x4829,0xc1fa,0x1041,0x22,0x21),
            (true,true,true,146_520_000,0x4829,0xc1fa,0x1041,0x22,0x21),
            (true,true,true,446_000_000,0x4819,0xc1fa,0x1041,0x22,0x21),
            (true,true,true,446_000_000,0x4829,0xbff1,0x1041,0x22,0x21),
            (true,true,true,446_000_000,0x4829,0xc1fa,0x1040,0x22,0x21),
            (true,true,true,446_000_000,0x4829,0xc1fa,0x1041,0xb4a2,0x21),
            (true,true,true,446_000_000,0x4829,0xc1fa,0x1041,0x22,0x20)
        ] {
            assert!(!allowed(owner,tx,watchdog,hz,chip,state,bias,current,value));
        }
    }
}
