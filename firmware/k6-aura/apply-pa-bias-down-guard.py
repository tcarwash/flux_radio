#!/usr/bin/env python3
"""Always block REG19 direct module writes; optionally add narrow bench gate.

Only touches regenerated, pinned Aura source. No flash/serial/RF interaction.
Do not add a module API or enable this in shipped firmware without review.
"""
from __future__ import annotations
import os
from pathlib import Path

root=Path(__file__).resolve().parent
pager=root/'build/aura-fd6818b-port/src/app/pager.rs'
policy=root/'pa-bias-down-guard.rs'
target=root/'build/aura-fd6818b-port/src/app/pa_bias_down_guard.rs'
enabled=os.environ.get('K6_PA_BIAS_BENCH','0')
if enabled not in ('0','1'):
    raise SystemExit('K6_PA_BIAS_BENCH must be 0 or 1')
text=pager.read_text()
def replace_once(old,new):
    global text
    if new in text: return
    if text.count(old)!=1:
        raise SystemExit(f'PA guard source anchor missing/ambiguous: {old[:90]}')
    text=text.replace(old,new,1)

replace_once('const MOD_NO_WRITE: [u8; 4] = [0x30, 0x33, 0x36, 0x37];',
             'const MOD_NO_WRITE: [u8; 5] = [0x19, 0x30, 0x33, 0x36, 0x37];')
if enabled=='1':
    replace_once('const MOD_GPIO: u8 = 0x33;', '''#[cfg(k6_pa_bias_bench)]
#[path = "pa_bias_down_guard.rs"]
mod pa_bias_down_guard;
const MOD_GPIO: u8 = 0x33;''')
    replace_once('    tone_active: bool,\n}', '''    tone_active: bool,
    #[cfg(k6_pa_bias_bench)]
    pa_bias_original: u16,
    #[cfg(k6_pa_bias_bench)]
    pa_bias_changed: bool,
}''')
    initializer='''    tone_active: false,
    #[cfg(k6_pa_bias_bench)]
    pa_bias_original: 0,
    #[cfg(k6_pa_bias_bench)]
    pa_bias_changed: false,'''
    # Module structs are initialized in: static, run_module and if_session.
    if text.count('    tone_active: false,') != 3:
        raise SystemExit('unexpected number of module context initializers')
    text=text.replace('    tone_active: false,',initializer)
    replace_once('    if reg == MOD_GPIO {', '''    if reg == 0x36 {
        // Bench-only driver step: either calibrated closed-loop, or the
        // PA-off RFIC exciter pair 0x0022/0x001a, never enabling PACTL.
        let owner = unsafe {
            core::ptr::read_volatile(addr_of!(LAST_SLOT)) == 30
                && core::ptr::read_volatile(addr_of!(LIVE_ACTIVE)).is_some()
                && (*addr_of!(MOD_CTX)).tx
                && (*addr_of!(MOD_CTX)).rx_hz == 446_000_000
        };
        if !owner || !crate::hal::txdog::ready() { return -1; }
        let current = app.radio.fd6818.reg_read(syst, 0x36);
        // With external PACTL disabled (0x0022), permit only a single
        // internal-driver decrement (0x001a) and exact restoration.
        // No APC-bias output, external PA enable, or unbounded gain codes.
        let driver_only = matches!(
            (current, value), (0x0022, 0x001a) | (0x001a, 0x0022)
        );
        let closed_loop = (current & 0xff00) == (value & 0xff00)
            && (current >> 8) >= 32
            && matches!(current & 0xff, 0xa2 | 0x9a)
            && matches!(value & 0xff, 0xa2 | 0x9a);
        if app.radio.fd6818.reg_read(syst, 0) != 0x4829
            || app.radio.fd6818.reg_read(syst, 0x30) != MOD_TX_STATE
            || !(driver_only || closed_loop) { return -1; }
        app.radio.fd6818.reg_write(syst, 0x36, value);
        if app.radio.fd6818.reg_read(syst, 0x36) != value {
            unsafe { mod_tx_off() };
            return -1;
        }
        return 0;
    }
    if reg == 0x19 {
        // Explicitly opt-in, host-owned, slot-30 live cable lab ONLY.
        // Ordinary modules can never change REG19 (see MOD_NO_WRITE).
        // Copy context fields before mod_tick() mutates the context;
        // no shared reference to mutable MOD_CTX spans that callback.
        let original = unsafe { (*addr_of!(MOD_CTX)).pa_bias_original };
        let tx_live = unsafe { (*addr_of!(MOD_CTX)).tx };
        let rx_hz = unsafe { (*addr_of!(MOD_CTX)).rx_hz };
        let owner = unsafe {
            core::ptr::read_volatile(addr_of!(LAST_SLOT)) == 30
                && core::ptr::read_volatile(addr_of!(LIVE_ACTIVE)).is_some()
        };
        let elapsed_ms = mod_tick() / 10;
        let now = app.radio.fd6818.reg_read(syst, 0x19);
        let driver = app.radio.fd6818.reg_read(syst, 0x36);
        let state = app.radio.fd6818.reg_read(syst, 0x30);
        let req = pa_bias_down_guard::BiasStep {
            original,
            requested: value,
            observed: now,
            driver,
            tx_state: state,
            tx_live,
            lab_owner: owner,
            elapsed_ms,
            rx_hz,
        };
        if !req.allowed() { return -1; }
        // Mark dirty BEFORE write so any failed readback still restores.
        unsafe { (*addr_of_mut!(MOD_CTX)).pa_bias_changed = true; }
        app.radio.fd6818.reg_write(syst, 0x19, value);
        if app.radio.fd6818.reg_read(syst, 0x19) != value {
            // The attempted write may have changed analog bias. Silence RF
            // before restoration; the normal host TX watchdog is independent.
            unsafe { mod_tx_off() };
            return -1;
        }
        return 0;
    }
    if reg == MOD_GPIO {''')
    replace_once('    rl!("K6 MOD tx on hz={} max={} ms", hz, ms);',
'''    if ms <= 1_800 {
        // Snapshot REG19 immediately after host enters low-power TX.
        // No module can pick or override this baseline.
        unsafe { (*addr_of_mut!(MOD_CTX)).pa_bias_original =
            app.radio.fd6818.reg_read(syst, 0x19); }
    }
    rl!("K6 MOD tx on hz={} max={} ms", hz, ms);''')
    replace_once('    app.radio.enter_rx(syst); // not end_tx: no roger tone\n    let power = app.sides[app.master].cfg.power;\n    app.radio.set_power(power);\n    rl!(\"K6 MOD tx off\");',
'''    if unsafe { (*addr_of!(MOD_CTX)).pa_bias_changed } {
        // PA must be OFF before restoring stock bias. Then enter RX.
        app.radio.cw_carrier_off(syst);
        let saved = unsafe { (*addr_of!(MOD_CTX)).pa_bias_original };
        app.radio.fd6818.reg_write(syst, 0x19, saved);
        if app.radio.fd6818.reg_read(syst, 0x19) != saved {
            rl!("K6 PA BIAS restore readback failed");
        }
        unsafe { (*addr_of_mut!(MOD_CTX)).pa_bias_changed = false; }
    }
    app.radio.enter_rx(syst); // not end_tx: no roger tone
    let power = app.sides[app.master].cfg.power;
    app.radio.set_power(power);
    rl!("K6 MOD tx off");''')
    target.write_bytes(policy.read_bytes())
else:
    if target.exists(): target.unlink()
pager.write_text(text)
print('PA BIAS guard: REG19 blocked in normal modules; experimental host guard:',enabled)
