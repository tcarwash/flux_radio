#!/usr/bin/env python3
"""Opt-in PA-on driver-gain lab, stacked on the slow + fast SSB exciter labs.

Dummy load only, never in a production build. It widens the REG36 whitelist from
the five PA-off codes to PA-on words that can only be at or BELOW the factory Low
setting: APC target <= 0xB4, driver field <= 4, vreg field <= 2, bit 6 clear. All of
the slow lab's owner, frequency, chip, bias, power-switch and watchdog checks stay.
K6_SSB_CHIP=4819 is the FD6818 (Orange) variant, whose factory Low word is 0xAAD7.
The lease limit goes from 650 to 2500 ms so the slow APC loop can settle.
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


if __name__ == '__main__':
    main()
