#!/usr/bin/env python3
"""Opt-in isolated SSB exciter lab. No flashing, no production API changes."""
import os
from pathlib import Path

def apply(text):
    def once(old,new):
        nonlocal text
        if text.count(old)!=1:raise ValueError('exciter anchor missing/ambiguous: '+old[:80])
        text=text.replace(old,new,1)
    if 'ssb_exciter_policy' in text:raise ValueError('fresh generated source required')
    once('const MOD_GPIO: u8 = 0x33;', '''#[path = "ssb_exciter_policy.rs"]
mod ssb_exciter_policy;
const MOD_GPIO: u8 = 0x33;''')
    # Never allow an exciter session to switch back to PA-on after the first
    # gain write. A second tx_on requires a new lease, as usual.
    once('    tone_active: bool,\n}', '    tone_active: bool,\n    ssb_exciter_dirty: bool,\n}')
    if text.count('    tone_active: false,')!=3:raise ValueError('module initializer count')
    text=text.replace('    tone_active: false,','    tone_active: false,\n    ssb_exciter_dirty: false,')
    once('    if reg == MOD_GPIO {', '''    if reg == 0x36 {
        let owner = unsafe {
            core::ptr::read_volatile(addr_of!(LAST_SLOT)) == 30
                && core::ptr::read_volatile(addr_of!(LIVE_ACTIVE)).is_some()
        };
        let (tx, hz) = unsafe {
            ((*addr_of!(MOD_CTX)).tx, (*addr_of!(MOD_CTX)).rx_hz)
        };
        if !owner || !tx || !crate::hal::txdog::ready() { return -1; }
        let chip = app.radio.fd6818.reg_read(syst, 0);
        let state = app.radio.fd6818.reg_read(syst, 0x30);
        let bias = app.radio.fd6818.reg_read(syst, 0x19);
        let current = app.radio.fd6818.reg_read(syst, 0x36);
        if !ssb_exciter_policy::allowed(owner, tx, true, hz, chip, state, bias, current, value) {
            return -1;
        }
        unsafe { (*addr_of_mut!(MOD_CTX)).ssb_exciter_dirty = true; }
        app.radio.fd6818.reg_write(syst, 0x36, value);
        if app.radio.fd6818.reg_read(syst, 0x36) != value {
            unsafe { mod_tx_off() };
            return -1;
        }
        return 0;
    }
    if reg == MOD_GPIO {''')
    once('    let ms = max_ms.clamp(1, MOD_TX_MAX_MS);', '''    // All TX on this isolated lab image is bounded to the original 650 ms.
    if max_ms > 650 { return -1; }
    let ms = max_ms.clamp(1, MOD_TX_MAX_MS);''')
    # Tighten the independent watchdog as well as the cooperative limit.
    # Its TIM14 wrap-based fallback still has a worst-case extra wrap.
    once('    crate::hal::txdog::limit(ms + 10_000);',
         '    crate::hal::txdog::limit(ms + 100);')
    once('    if on != 0 {\n        app.radio.cw_carrier_on(syst);', '''    if on != 0 {
        if unsafe { (*addr_of!(MOD_CTX)).ssb_exciter_dirty } { return -1; }
        app.radio.cw_carrier_on(syst);''')
    once('    app.radio.enter_rx(syst); // not end_tx: no roger tone\n    let power = app.sides[app.master].cfg.power;\n    app.radio.set_power(power);\n    rl!("K6 MOD tx off");', '''    if unsafe { (*addr_of!(MOD_CTX)).ssb_exciter_dirty } {
        app.radio.cw_carrier_off(syst);
        unsafe { (*addr_of_mut!(MOD_CTX)).ssb_exciter_dirty = false; }
    }
    app.radio.enter_rx(syst); // not end_tx: no roger tone
    let power = app.sides[app.master].cfg.power;
    app.radio.set_power(power);
    rl!("K6 MOD tx off");''')
    return text

def main():
    root=Path(__file__).resolve().parent
    pager=root/'build/aura-fd6818b-port/src/app/pager.rs'
    text=pager.read_text()
    enabled=os.getenv('K6_SSB_EXCITER_BENCH','0')
    if enabled not in ('0','1'):raise SystemExit('invalid exciter flag')
    if enabled=='0':
        if 'ssb_exciter_policy' in text:raise SystemExit('exciter source present; reset generated checkout')
        return
    if os.getenv('K6_PA_BIAS_BENCH','0')!='0':raise SystemExit('incompatible PA lab')
    if os.getenv('K6_LIVE_SERIAL')!='1' or os.getenv('K6_LEAN_TXDOG')!='1':
        raise SystemExit('protected live cable and independent watchdog required')
    if 'const MOD_NO_WRITE: [u8; 5] = [0x19, 0x30, 0x33, 0x36, 0x37];' not in text:
        raise SystemExit('base PA denylist missing')
    updated=apply(text)
    (pager.parent/'ssb_exciter_policy.rs').write_bytes((root/'ssb-exciter-policy.rs').read_bytes())
    pager.write_text(updated)
if __name__=='__main__':main()
