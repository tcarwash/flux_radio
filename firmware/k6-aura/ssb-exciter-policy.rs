// Narrow research-only REG36 envelope actuator. No PACTL or APC target writes.
pub fn allowed(owner: bool, tx: bool, watchdog: bool, hz: u32, chip: u16,
               state: u16, bias: u16, current: u16, value: u16) -> bool {
    owner && tx && watchdog && hz == 446_000_000 && chip == 0x4829 &&
    state == 0xc1fa && bias == 0x1041 &&
    matches!(current, 0x22 | 0x1a | 0x12 | 0x0a | 0x02) &&
    matches!(value, 0x22 | 0x1a | 0x12 | 0x0a | 0x02)
}

#[cfg(test)]
mod tests {
    use super::allowed;
    #[test]
    fn exhaustively_only_five_values() {
        for v in 0..=u16::MAX {
            assert_eq!(allowed(true,true,true,446_000_000,0x4829,0xc1fa,0x1041,0x22,v),
                       matches!(v,0x22|0x1a|0x12|0x0a|0x02));
        }
    }
    #[test]
    fn rejects_bad_state() {
        assert!(!allowed(false,true,true,446_000_000,0x4829,0xc1fa,0x1041,0x22,0x1a));
        assert!(!allowed(true,false,true,446_000_000,0x4829,0xc1fa,0x1041,0x22,0x1a));
        assert!(!allowed(true,true,false,446_000_000,0x4829,0xc1fa,0x1041,0x22,0x1a));
        assert!(!allowed(true,true,true,146_520_000,0x4829,0xc1fa,0x1041,0x22,0x1a));
        assert!(!allowed(true,true,true,446_000_000,0x4828,0xc1fa,0x1041,0x22,0x1a));
        assert!(!allowed(true,true,true,446_000_000,0x4829,0xbff1,0x1041,0x22,0x1a));
        assert!(!allowed(true,true,true,446_000_000,0x4829,0xc1fa,0x1040,0x22,0x1a));
        assert!(!allowed(true,true,true,446_000_000,0x4829,0xc1fa,0x1041,0xb4a2,0x1a));
    }
}
