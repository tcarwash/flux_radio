#!/usr/bin/env python3
"""Additional opt-in fast PA-off gain path, ONLY atop strict slow lab policy.

Never enabled in stock firmware, and not hardware qualified until independently
reviewed. First REG36 write uses full physical-state preflight and readback.
Subsequent writes have software state/lease/power guards, tracked shadow,
and periodically check hardware readback. Other RFIC writes (except phase REG70)
disarm fast gain mode.
"""
import os
from pathlib import Path

def apply(s: str)->str:
    def once(a,b):
        nonlocal s
        if s.count(a)!=1:raise ValueError('missing/ambiguous fast SSB anchor: '+a[:60])
        s=s.replace(a,b,1)
    if 'ssb_exciter_fast_armed' in s:raise ValueError('fast policy already present')
    once('    ssb_exciter_dirty: bool,',
         '    ssb_exciter_dirty: bool,\n    ssb_exciter_fast_armed: bool,\n    ssb_exciter_shadow: u16,\n    ssb_exciter_fast_count: u8,')
    if s.count('    ssb_exciter_dirty: false,') != 3:raise ValueError('fast context initializer count')
    s=s.replace('    ssb_exciter_dirty: false,',
                '    ssb_exciter_dirty: false,\n    ssb_exciter_fast_armed: false,\n    ssb_exciter_shadow: 0,\n    ssb_exciter_fast_count: 0,')
    once('''    mod_tx_guard();
    let (app, syst) = unsafe { mod_ctx() };
    if reg == 0x36 {
        let owner = unsafe {''', '''    mod_tx_guard();
    // Any RFIC configuration write other than the approved phase update
    // invalidates the cached gain preflight. The ordinary denylist follows.
    if reg != 0x36 && reg != 0x70 {
        unsafe { (*addr_of_mut!(MOD_CTX)).ssb_exciter_fast_armed = false; }
    }
    let (app, syst) = unsafe { mod_ctx() };
    if reg == 0x36 {
        if unsafe { (*addr_of!(MOD_CTX)).ssb_exciter_fast_armed } {
            let owner = unsafe {
                core::ptr::read_volatile(addr_of!(LAST_SLOT)) == 30
                && core::ptr::read_volatile(addr_of!(LIVE_ACTIVE)).is_some()
            };
            let c = unsafe { &*addr_of!(MOD_CTX) };
            let permitted = owner && c.tx && c.rx_hz == 446_000_000
                && crate::hal::txdog::ready()
                && !unsafe { mod_power_off_requested() }
                && matches!(value, 0x22|0x1a|0x12|0x0a|0x02)
                && matches!(c.ssb_exciter_shadow, 0x22|0x1a|0x12|0x0a|0x02);
            if !permitted {
                let _ = (app, syst);
                unsafe { mod_tx_off() };
                return -1;
            }
            app.radio.fd6818.reg_write(syst, 0x36, value);
            unsafe {
                let c = &mut *addr_of_mut!(MOD_CTX);
                c.ssb_exciter_shadow = value;
                c.ssb_exciter_fast_count = c.ssb_exciter_fast_count.wrapping_add(1);
            }
            // At this diagnostic stage, verify every 16th write; the phase
            // module must reserve timing headroom for this check.
            if unsafe { (*addr_of!(MOD_CTX)).ssb_exciter_fast_count } & 15 == 0 {
                if app.radio.fd6818.reg_read(syst, 0x36) != value {
                    let _ = (app, syst);
                    unsafe { mod_tx_off() };
                    return -1;
                }
            }
            let _ = (app, syst);
            mod_tx_guard();
            return if unsafe { (*addr_of!(MOD_CTX)).tx } {0} else {-1};
        }
        let owner = unsafe {''')
    once('''        return if unsafe { (*addr_of!(MOD_CTX)).tx } { 0 } else { -1 };
    }
    if reg == MOD_GPIO {''', '''        if unsafe { (*addr_of!(MOD_CTX)).tx } {
            unsafe {
                let c = &mut *addr_of_mut!(MOD_CTX);
                c.ssb_exciter_fast_armed = true;
                c.ssb_exciter_shadow = value;
                c.ssb_exciter_fast_count = 0;
            }
            return 0;
        }
        return -1;
    }
    if reg == MOD_GPIO {''')
    once('''        c.tx = false;
    }
    let (app, syst) = unsafe { mod_ctx() };''', '''        c.tx = false;
        c.ssb_exciter_fast_armed = false;
        c.ssb_exciter_shadow = 0;
        c.ssb_exciter_fast_count = 0;
    }
    let (app, syst) = unsafe { mod_ctx() };''')
    # Any deliberate PA-off callback rewrites 0x36 to 0x22; invalidate shadow.
    once('''    } else {
        app.radio.cw_carrier_off(syst);
    }
    0
}''', '''    } else {
        app.radio.cw_carrier_off(syst);
        unsafe { (*addr_of_mut!(MOD_CTX)).ssb_exciter_fast_armed = false; }
    }
    0
}''')
    return s

def main():
    root=Path(__file__).resolve().parent
    page=root/'build/aura-fd6818b-port/src/app/pager.rs'
    mode=os.getenv('K6_SSB_EXCITER_FAST_BENCH','0')
    if mode not in ('0','1'):raise SystemExit('invalid fast lab flag')
    text=page.read_text()
    if mode=='0':
        if 'ssb_exciter_fast_armed' in text:raise SystemExit('fast source not reset')
        return
    if os.getenv('K6_SSB_EXCITER_BENCH','0')!='1' or os.getenv('K6_PA_BIAS_BENCH','0')!='0':
        raise SystemExit('fast mode strictly requires isolated slow lab and no PA bias bench')
    if os.getenv('K6_LEAN_TXDOG','0')!='1' or os.getenv('K6_LIVE_SERIAL','0')!='1':
        raise SystemExit('fast mode requires txdog and live module ownership')
    if 'ssb_exciter_policy::allowed' not in text:raise SystemExit('slow preflight missing')
    page.write_text(apply(text))
if __name__=='__main__':main()
