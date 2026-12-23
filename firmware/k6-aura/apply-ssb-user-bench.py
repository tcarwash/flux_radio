#!/usr/bin/env python3
"""Opt-in (K6_SSB_USER=1), stacked on the SSB labs: the module in library slot 29 may key up on
every PTT press, for up to 31 s, started from the radio with no cable. Dummy load only, never in
a production build. Frequency (446.000), power (factory Low), REG_36 whitelist, power-switch and
watchdog checks stay as the labs have them.
"""
import os
import re
from pathlib import Path

OWNER = (r'core::ptr::read_volatile\(addr_of!\(LAST_SLOT\)\) == 30\s*'
         r'&& core::ptr::read_volatile\(addr_of!\(LIVE_ACTIVE\)\)\.is_some\(\)')
HELPERS = '''/// Lab only: the library slot whose module may key again and again, without the cable
const SSB_USER_SLOT: u8 = 29;
fn ssb_user() -> bool {
    unsafe { core::ptr::read_volatile(addr_of!(LAST_SLOT)) == SSB_USER_SLOT }
}
fn ssb_owner() -> bool {
    ssb_user() || unsafe {
        core::ptr::read_volatile(addr_of!(LAST_SLOT)) == 30
            && core::ptr::read_volatile(addr_of!(LIVE_ACTIVE)).is_some()
    }
}
const MOD_GPIO: u8 = 0x33;'''


def pager(s):
    s, n = re.subn(OWNER, 'ssb_owner()', s)
    if n != 3:
        raise ValueError(f'owner checks: {n}')
    for old, new in (('const MOD_GPIO: u8 = 0x33;', HELPERS),
                     ('max_ms > 4200', 'max_ms > if ssb_user() { 31_000 } else { 4200 }'),
                     ('|| unsafe { (*addr_of!(MOD_CTX)).ssb_exciter_used }',
                      '|| (!ssb_user() && unsafe { (*addr_of!(MOD_CTX)).ssb_exciter_used })')):
        if s.count(old) != 1:
            raise ValueError('user anchor ' + old)
        s = s.replace(old, new)
    return s


def main():
    mode = os.getenv('K6_SSB_USER', '0')
    if mode not in ('0', '1'):
        raise SystemExit('K6_SSB_USER must be 0 or 1')
    if mode == '0':
        return
    if os.getenv('K6_SSB_MIC') != '1':
        raise SystemExit('K6_SSB_USER needs K6_SSB_MIC=1')
    p = Path(__file__).resolve().parent / 'build/aura-fd6818b-port/src/app/pager.rs'
    p.write_text(pager(p.read_text()))


if __name__ == '__main__':
    main()
