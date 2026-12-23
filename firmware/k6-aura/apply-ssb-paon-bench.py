#!/usr/bin/env python3
"""Opt-in PA-on driver-gain lab, stacked on the slow + fast SSB exciter labs.

Dummy load only, never in a production build. It widens the REG36 whitelist from
the five PA-off codes to PA-on words that can only be at or BELOW the factory Low
setting: APC target <= 0xB4, driver field <= 4, vreg field <= 2, bit 6 clear. All of
the slow lab's owner, frequency, chip, bias, power-switch and watchdog checks stay.
K6_SSB_CHIP=4819 is the FD6818 (Orange) variant, whose factory Low word is 0xAAD7.
The lease limit goes from 650 to 2500 ms so the slow APC loop can settle.
K6_SSB_MIC=1 (live microphone SSB) lets a keyed module switch the mic converter on,
REG_30 0xC1FA -> 0xC1FE and nothing else, and raises the lease limit to 4200 ms. It also
clocks the keyed module's REG_36 and REG_70 writes at about 4 MHz: the stock driver takes 50 us a
write, 110 us while DMA samples the mic, and live SSB needs two writes and its arithmetic in 400 us.
"""
import os
from pathlib import Path

PRED = '''
/// PA-off exciter codes, or a PA-on word no higher than factory Low (0xB4A2).
pub fn code(v: u16) -> bool {
    matches!(v, 0x22 | 0x1a | 0x12 | 0x0a | 0x02)
        || (v >> 8 <= 0xb4 && v & 0xc0 == 0x80 && (v >> 3) & 7 <= 4 && v & 7 <= 2)
}
'''

PRED_4819 = '''
/// PA off, or a PA-on word no higher than this chip's factory Low (0xAAD7).
pub fn code(v: u16) -> bool {
    v == 0x7f || (v >> 8 <= 0xaa && v & 0xc0 == 0xc0 && (v >> 3) & 7 <= 2)
}
'''
TEST_4819 = '''#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn never_above_factory_low() {
        for v in 0..=u16::MAX {
            if code(v) && v & 0x80 != 0 {
                assert!(v >> 8 <= 0xaa && (v >> 3) & 7 <= 2 && v & 0x40 != 0);
            }
        }
        assert!(code(0xaad7) && !code(0xabd7) && !code(0xaadf) && !code(0xaaff) && !code(0xaa97));
        assert!(!allowed(true, true, true, 446_000_000, 0x4829, 0xc1fa, 0x1041, 0x7f, 0xaad7));
        assert!(!allowed(true, true, true, 146_520_000, 0x4819, 0xc1fa, 0x1041, 0x7f, 0xaad7));
    }
}
'''


def policy(s, chip='4829'):
    old = '''    matches!(current, 0x22 | 0x1a | 0x12 | 0x0a | 0x02) &&
    matches!(value, 0x22 | 0x1a | 0x12 | 0x0a | 0x02)
}
'''
    if s.count(old) != 1:
        raise ValueError('policy anchor')
    if chip == '4819':
        s = s.replace(old, '    code(current) && code(value)\n}\n' + PRED_4819).replace('0x4829', '0x4819')
        return s[:s.index('#[cfg(test)]')] + TEST_4819
    s = s.replace(old, '    code(current) && code(value)\n}\n' + PRED)
    return s[:s.index('#[cfg(test)]')] + '''#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn never_above_factory_low() {
        for v in 0..=u16::MAX {
            if code(v) && v & 0x80 != 0 {
                assert!(v >> 8 <= 0xb4 && (v >> 3) & 7 <= 4 && v & 7 <= 2 && v & 0x40 == 0);
            }
        }
        assert!(code(0xb4a2) && !code(0xb5a2) && !code(0xb4aa) && !code(0xb4a3) && !code(0xb4e2));
        assert!(!allowed(true, true, true, 146_520_000, 0x4829, 0xc1fa, 0x1041, 0x22, 0xb4a2));
        assert!(!allowed(true, true, false, 446_000_000, 0x4829, 0xc1fa, 0x1041, 0x22, 0xb4a2));
    }
}
'''


def pager(s):
    a = 'matches!(value, 0x22|0x1a|0x12|0x0a|0x02)'
    b = 'matches!(c.ssb_exciter_shadow, 0x22|0x1a|0x12|0x0a|0x02)'
    lease = 'max_ms > 650'
    for x in (a, b, lease):
        if s.count(x) != 1:
            raise ValueError('pager anchor ' + x)
    return (s.replace(a, 'ssb_exciter_policy::code(value)')
             .replace(b, 'ssb_exciter_policy::code(c.ssb_exciter_shadow)')
             .replace(lease, 'max_ms > 2500'))


def mic_policy(s):
    if s.count('state == 0xc1fa') != 1:
        raise ValueError('mic policy anchor')
    return s.replace('state == 0xc1fa', 'matches!(state, 0xc1fa | 0xc1fe)')


def mic_pager(s):
    a = '    } else if MOD_NO_WRITE.contains(&reg) {'
    if s.count(a) != 1 or s.count('max_ms > 2500') != 1:
        raise ValueError('mic pager anchor')
    s = s.replace(a, """    } else if reg == 0x30 && unsafe { (*addr_of!(MOD_CTX)).tx }
        && matches!(value, MOD_TX_STATE | 0xc1fe) {
        // the mic converter's enable bit, for live SSB
""" + a)
    return s.replace('max_ms > 2500', 'max_ms > 4200')


FAST = '''
    /// REG_36 / REG_70 of a keyed lab module: the same frame as write_reg, clocked as fast as the
    /// port allows, which stays under the chip's 8 MHz. Calls to delay() here cost most of the 51 us
    /// this once took with the mic DMA running.
    pub(crate) fn reg_write_fast(&mut self, addr: u8, value: u16) {
        let set = 0x4800_0418 as *mut u32; // GPIOB BSRR: PB3 select, PB5 clock, PB6 data
        let mut v = ((addr as u32 & 0x7F) << 24) | ((value as u32) << 8);
        unsafe {
            set.write_volatile(1 << 19);
            cortex_m::asm::nop();
            for _ in 0..24 {
                set.write_volatile(if v & 0x8000_0000 != 0 { 1 << 21 | 1 << 6 } else { 1 << 21 | 1 << 22 });
                v <<= 1;
                cortex_m::asm::nop();
                cortex_m::asm::nop();
                set.write_volatile(1 << 5);
                cortex_m::asm::nop();
                cortex_m::asm::nop();
            }
            cortex_m::asm::nop();
            set.write_volatile(1 << 3);
            cortex_m::asm::nop();
            cortex_m::asm::nop();
            set.write_volatile(1 << 21);
        }
    }

    /// Its read-back, at about 2 MHz.
    pub(crate) fn reg_read_fast(&mut self, addr: u8) -> u16 {
        let set = 0x4800_0418 as *mut u32;
        let idr = 0x4800_0410 as *const u32;
        let mut v = ((addr as u32) | 0x80) << 24;
        let mut data = 0u16;
        unsafe {
            set.write_volatile(1 << 19);
            cortex_m::asm::delay(12);
            for _ in 0..8 {
                set.write_volatile(1 << 21 | if v & 0x8000_0000 != 0 { 1 << 6 } else { 1 << 22 });
                v <<= 1;
                cortex_m::asm::delay(12);
                set.write_volatile(1 << 5);
                cortex_m::asm::delay(12);
            }
            set.write_volatile(1 << 21);
            board::set_fd6818_sda_input(self.gpiob);
            cortex_m::asm::delay(24);
            for _ in 0..16 {
                set.write_volatile(1 << 5);
                data = data << 1 | (idr.read_volatile() >> 6 & 1) as u16;
                cortex_m::asm::delay(12);
                set.write_volatile(1 << 21);
                cortex_m::asm::delay(24);
            }
            board::set_fd6818_sda_output(self.gpiob);
            set.write_volatile(1 << 3);
            cortex_m::asm::delay(12);
            set.write_volatile(1 << 21 | 1 << 22);
        }
        data
    }
'''


def fast_driver(s):
    a = '    pub(crate) fn reg_write('
    if s.count(a) != 1:
        raise ValueError('fast driver anchor')
    return s.replace(a, FAST.lstrip('\n') + '\n' + a)


def fast_pager(s):
    i = s.index('unsafe extern "C" fn mod_fd_write(')
    j = s.index('if unsafe { (*addr_of!(MOD_CTX)).ssb_exciter_fast_armed } {', i)
    k = s.index('let owner = unsafe {', s.index('& 15 == 0', j))
    m = s.index('\n}\n', k)
    head, armed, rest, tail = s[:j], s[j:k], s[k:m], s[m:]
    w, r = 'app.radio.fd6818.reg_write(syst, 0x36, value);', 'app.radio.fd6818.reg_read(syst, 0x36) != value'
    last = '    app.radio.fd6818.reg_write(syst, reg, value);'
    if armed.count(w) != 1 or armed.count(r) != 1 or rest.count(last) != 1:
        raise ValueError('fast pager anchor')
    armed = armed.replace(w, 'app.radio.fd6818.reg_write_fast(0x36, value);').replace(
        r, 'app.radio.fd6818.reg_read_fast(0x36) != value')
    rest = rest.replace(last, '''    if reg == 0x70 && unsafe { (*addr_of!(MOD_CTX)).tx } {
        app.radio.fd6818.reg_write_fast(reg, value);
        return 0;
    }
''' + last)
    return head + armed + rest + tail


def main():
    mode = os.getenv('K6_SSB_PAON_BENCH', '0')
    if mode not in ('0', '1'):
        raise SystemExit('invalid PA-on lab flag')
    if mode == '0':
        return
    if os.getenv('K6_SSB_EXCITER_FAST_BENCH', '0') != '1':
        raise SystemExit('PA-on lab requires the slow and fast exciter labs')
    app = Path(__file__).resolve().parent / 'build/aura-fd6818b-port/src/app'
    chip = os.getenv('K6_SSB_CHIP', '4829')
    if chip not in ('4829', '4819') or ('fd6818b' in os.getenv('K6_AURA_FEATURES', 'fd6818b').split(',')) != (chip == '4829'):
        raise SystemExit('PA-on lab chip does not match the build target')
    for name, fn in (('pager.rs', pager), ('ssb_exciter_policy.rs', lambda s: policy(s, chip))):
        p = app / name
        p.write_text(fn(p.read_text()))
    if os.getenv('K6_SSB_MIC', '0') == '1':
        for name, fn in (('pager.rs', lambda s: fast_pager(mic_pager(s))), ('ssb_exciter_policy.rs', mic_policy)):
            p = app / name
            p.write_text(fn(p.read_text()))
        p = app.parent / ('drivers/fd6818b.rs' if chip == '4829' else 'drivers/fd6818.rs')
        p.write_text(fast_driver(p.read_text()))


if __name__ == '__main__':
    main()
