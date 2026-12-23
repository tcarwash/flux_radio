#!/usr/bin/env python3
"""K6_SSB_TX=1: let a keyed module make SSB on the FD6818B or FD6818 (c/k6/mod/ssb_usb.c).

While the module transmitter is on (mod_tx_on: FCC 2 m / 70 cm only, watchdog), a module may also
write REG_70, the mic converter's bit of REG_30, and REG_36, the PA word. The PA target in REG_36 is
clamped to the value the radio's calibration gives FM at the VFO's power setting, and the other
fields stay within the codes FM uses there. Writes are clocked fast: live SSB needs two of them in
every 250 us.

PTT in USB mode works as in FM: the VFO screen stays, in its transmit view, and the transmit
frequency, power and time-out are the VFO's. It sends SSB or nothing: where the module can't run
(another band, band lock, module not installed, PTT over the cable) the radio says TX PROHIBITED
instead of sending FM. A module that keys with the PA off, as SSB USB does, also has to pass the
radio's own band lock and TX setting.

  apply-ssb-tx.py AURA_PORT
"""
import os
import sys
from pathlib import Path

POLICY = '''/// The PA target FM would use for this key-up: the most a module's SSB may ask for
static mut SSB_CAP: u8 = 0;
/// The over PTT asked for got on the air
static mut SSB_KEYED: bool = false;
static mut SSB_DIRTY: bool = false;

/// REG_36 / REG_30 / REG_70 of a keyed module: Some(result) if handled here
fn ssb_write(app: &mut App, reg: u8, value: u16) -> Option<i32> {
    if !matches!(reg, 0x30 | 0x36 | 0x70) || !unsafe { (*addr_of!(MOD_CTX)).tx } {
        return None;
    }
    if reg == 0x30 {
        if !matches!(value, MOD_TX_STATE | 0xc1fe) { return Some(-1); }
    }
    let mut v = value;
    if reg == 0x36 {
        // PA off, or the codes FM uses, and the target no higher than FM's
        let off = matches!(v, 0x22 | 0x1a | 0x12 | 0x0a | 0x02);
        if !off && !(v & 0xc0 == 0x80 && (v >> 3) & 7 <= 4 && v & 7 <= 2) { return Some(-1); }
        let cap = unsafe { SSB_CAP };
        if (v >> 8) as u8 > cap { v = (cap as u16) << 8 | v & 0xff; }
        unsafe { SSB_DIRTY = true };
    }
    app.radio.fd6818.reg_write_fast(reg, v);
    Some(0)
}

/// The power FM would use here, as the PA target
fn ssb_target(app: &mut App) -> u8 {
    let c = &app.sides[app.master].cfg;
    let (hz, power) = (c.tx_freq_hz, c.power);
    app.storage.read_pa_calibration(hz, power).unwrap_or(0)
}

/// PTT in USB mode on 70 cm (and 2 m on the BK4829): send one over with the SSB USB module from its library slot.
/// The main loop draws the VFO screen's transmit view (ssb_tx) and then runs it.
pub(super) fn ssb_ptt(app: &mut App) -> bool {
    let hz = app.sides[app.master].cfg.tx_freq_hz;
    if !app.radio.ptt_asserted()
        || !((420_000_000..=450_000_000).contains(&hz) || (144_000_000..=148_000_000).contains(&hz))
        || !BandLock::from_u8(app.settings.band_lock).tx_ranges().allows(hz)
    {
        return false;
    }
    #[cfg(k6_mode_registry)]
    {
        if let Some(slot) = registered_mode_slot(app, 0x0103) {
            unsafe { SSB_KEYED = false };
            app.watching = app.master;
            app.ssb_tx = true;
            queue_lib_run(slot);
            return true;
        }
        return false;
    }
    #[cfg(not(k6_mode_registry))]
    {
        unsafe { CB_NOR = &mut app.storage.norflash as *mut _; }
        for slot in (0..KL_SLOTS as u8).rev() {
            let mut info = ffi::KlInfo::default();
            if unsafe { ffi::kl_info(slot as i32, &LIB_FL, &mut info) } == 0
                && info.level == 7
                && info.name == *b"SSB USB\\0\\0\\0\\0\\0"
            {
                unsafe { SSB_KEYED = false };
                app.watching = app.master;
                app.ssb_tx = true;
                queue_lib_run(slot);
                return true;
            }
        }
        false
    }
}

const MOD_GPIO: u8 = 0x33;'''


# SSB is as wide as 3 kHz to a side of the dial (SL_EDGE in ssb_usb.c)
LOCK = '''    if quiet {
        let lock = BandLock::from_u8(app.settings.band_lock).tx_ranges();
        if app.settings.tx_forbid || !lock.allows(hz - 3000) || !lock.allows(hz + 3000) {
            return -1;
        }
    }
    let power = if quiet { app.sides[app.master].cfg.power } else { fd6818::Power::Low };
    // the radio's own time-out, too
    let ms = if quiet && app.settings.tot_level != 0 { ms.min(app.settings.tot_seconds() as u32 * 1000) } else { ms };
    let until = mod_tick().wrapping_add(ms * 10);
'''

# The module has no 2 m PA curve for the FD6818 yet, so 2 m is refused there.
RANGE_2M = ' || (144_000_000..=148_000_000).contains(&hz)'


def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'ssb tx anchor ({text.count(old)}): {old[:70]}')
    return text.replace(old, new)


# The FD6818 (0x4819, Orange) PA word: off is 0x7F, on has bits 7-6 set (FM: 0xD7 at Low, 0xFF above).
PA_4829 = '''        let off = matches!(v, 0x22 | 0x1a | 0x12 | 0x0a | 0x02);
        if !off && !(v & 0xc0 == 0x80 && (v >> 3) & 7 <= 4 && v & 7 <= 2) { return Some(-1); }
'''
PA_4819 = '''        let off = v == 0x7f;
        let most = if app.sides[app.master].cfg.power == fd6818::Power::Low { 2 } else { 7 };
        if !off && !(v & 0xc0 == 0xc0 && (v >> 3) & 7 <= most) { return Some(-1); }
'''


def pager(s, b_chip):
    s = once(s, 'const MOD_GPIO: u8 = 0x33;', POLICY if b_chip else once(once(POLICY, PA_4829, PA_4819), RANGE_2M, ''))
    head = 'unsafe extern "C" fn mod_fd_write(reg: u8, value: u16) -> i32 {\n    mod_tx_guard();\n    let (app, syst) = unsafe { mod_ctx() };\n'
    s = once(s, head, head + '    if let Some(r) = ssb_write(app, reg, value) {\n        return r;\n    }\n')
    on = '    app.radio.fd6818.reg_write(syst, 0x30, MOD_TX_STATE);\n'
    s = once(s, on, on + '    unsafe { SSB_CAP = if quiet { app.radio.fd6818.ssb_pa_target() } else { (app.radio.fd6818.reg_read(syst, 0x36) >> 8) as u8 } };\n')
    # Bit 31 of tx_on's time: key with the PA off, so no plain carrier goes out before the module's
    # own signal. Older firmware clamps such a value to its longest time and keys as usual.
    s = once(s, '    let ms = max_ms.clamp(1, MOD_TX_MAX_MS);\n',
             '    let quiet = max_ms & 0x8000_0000 != 0;\n    let ms = (max_ms & 0x7fff_ffff).clamp(1, MOD_TX_MAX_MS);\n')
    lock = '    disarm(app, syst);\n'
    k = s.index(lock, s.index('unsafe extern "C" fn mod_tx_on(max_ms: u32)'))
    s = s[:k] + LOCK + s[k:]
    k = s.index('unsafe extern "C" fn mod_tx_on(max_ms: u32)')
    for old in ('    app.radio.set_power(fd6818::Power::Low);\n', '&mut app.storage, hz, fd6818::Power::Low);\n'):
        s = s[:k] + s[k:].replace(old, old.replace('fd6818::Power::Low', 'power'), 1)
    key = '    let ok = app.radio.enter_tx(syst);\n'
    k = s.index(key, s.index('unsafe extern "C" fn mod_tx_on(max_ms: u32)'))
    s = s[:k] + '    app.radio.fd6818.ssb_quiet(quiet);\n' + key + '    app.radio.fd6818.ssb_quiet(false);\n' + s[k + len(key):]
    k = s.index('        c.tx = true;\n', k)
    s = s[:k] + '        SSB_KEYED = true;\n' + s[k:]
    # tx_pa(2), not keyed: bit 0 is set if PTT asked for this over, bits 8-15 are the PA target of the
    # VFO's power setting. Older firmware says -1.
    pa = 'unsafe extern "C" fn mod_tx_pa(on: i32) -> i32 {\n    mod_tx_guard();\n    if !unsafe { (*addr_of!(MOD_CTX)).tx } {\n'
    s = once(s, pa, pa + '        if on == 2 && unsafe { !(*addr_of!(MOD_CTX)).app.is_null() } {\n'
             '            let (app, _) = unsafe { mod_ctx() };\n'
             '            return (ssb_target(app) as i32) << 8 | app.ssb_tx as i32;\n        }\n')
    # A PTT over is on the VFO's transmit frequency.
    gpio = '    let gpio = app.radio.fd6818.reg_read(syst, MOD_GPIO);\n    let t0 = uptime::now();\n    unsafe {\n        MOD_EXIT'
    s = once(s, gpio, gpio.replace('    unsafe {', '    let hz = if app.ssb_tx { app.sides[app.master].cfg.tx_freq_hz } else { app.master_freq_hz() };\n    unsafe {'))
    k = s.index('fn run_module(')
    s = s[:k] + s[k:].replace('            rx_hz: app.master_freq_hz(),\n', '            rx_hz: hz,\n', 1)
    run = '        lib_run(app, syst, slot);\n'
    s = once(s, run, '        // let go before it began: nothing to send\n'
             '        if !app.ssb_tx || app.radio.ptt_asserted() {\n            lib_run(app, syst, slot);\n        }\n'
             '        if core::mem::replace(&mut app.ssb_tx, false) {\n'
             '            app.dual_hold_ticks = super::DUAL_STANDBY_HOLD_TICKS;\n'
             '            app.tx_prohibited = unsafe { !SSB_KEYED } && app.radio.ptt_asserted();\n        }\n')
    off = '    app.radio.enter_rx(syst); // not end_tx: no roger tone\n    let power = app.sides[app.master].cfg.power;'
    i = s.index('unsafe extern "C" fn mod_tx_off() {')
    k = s.index(off, i)
    s = s[:k] + '    if unsafe { core::mem::replace(&mut *addr_of_mut!(SSB_DIRTY), false) } {\n        app.radio.cw_carrier_off(syst);\n    }\n' + s[k:]
    return s


def tx(s):
    anchor = '        if app.settings.busy_lock && app.radio.rssi_open() {\n            return;\n        }\n'
    return once(s, anchor, anchor +
                '        if app.sides[app.master].cfg.modulation == crate::device::radio::Modulation::Usb\n'
                '        {\n            app.tx_prohibited = !super::pager::ssb_ptt(app);\n            return;\n        }\n')


def state(s):
    s = once(s, '    transmitting: bool,\n', '    transmitting: bool,\n    /// an SSB over: PTT held in USB mode\n    ssb_tx: bool,\n')
    s = once(s, '            transmitting: false,\n', '            transmitting: false,\n            ssb_tx: false,\n')
    return once(s, '        self.transmitting || self.cw_tx_active\n    }\n',
                '        self.transmitting || self.cw_tx_active || self.ssb_tx\n    }\n'
                '    pub fn ssb_over(&self) -> bool {\n        self.ssb_tx\n    }\n')


def loop(s):
    old = '        // Screen: redraw on every_50ms regardless of TX/RX\n        if due.every_50ms {\n'
    return once(s, old, old.replace('every_50ms {', 'every_50ms || app.ssb_over() {'))


def driver(s):
    paon = {}
    path = Path(__file__).resolve().parent / 'apply-ssb-paon-bench.py'
    exec(compile(path.read_text(), str(path), 'exec'), paon)
    fast = paon['FAST']
    fast = fast[:fast.index('    /// Its read-back')]
    anchor = '    pub(crate) fn reg_write('
    s = once(s, anchor, fast.lstrip('\n') +
             '    pub(crate) fn ssb_quiet(&mut self, on: bool) {\n        SSB_QUIET.store(on as u8, core::sync::atomic::Ordering::Relaxed);\n    }\n\n' +
             '    pub(crate) fn ssb_pa_target(&self) -> u8 {\n        self.pa_target\n    }\n\n' + anchor)
    off = 'PA_OFF_VALUE' if 'const PA_OFF_VALUE: u16 = 0x007F;' in s else '0x0002'
    s = once(s, 'const PA_OFF_VALUE', 'static SSB_QUIET: core::sync::atomic::AtomicU8 = core::sync::atomic::AtomicU8::new(0);\nconst PA_OFF_VALUE')
    write = '        let value = ((self.pa_target as u16) << 8) | gain;\n        self.write_reg(syst, REG_PA, value);\n'
    return once(s, write, write.replace('REG_PA, value', 'REG_PA, if SSB_QUIET.load(core::sync::atomic::Ordering::Relaxed) != 0 { ' + off + ' } else { value }'))


def main():
    mode = os.getenv('K6_SSB_TX', '0')
    if mode not in ('0', '1'):
        raise SystemExit('K6_SSB_TX must be 0 or 1')
    if mode == '0':
        return
    b_chip = 'fd6818b' in os.getenv('K6_AURA_FEATURES', '').split(',')
    src = Path(sys.argv[1]) / 'src'
    if 'fn ssb_write(' in (src / 'app/pager.rs').read_text():
        return  # the build script passes its patch list twice
    p = src / 'app/pager.rs'
    p.write_text(pager(p.read_text(), b_chip))
    p = src / 'app/mod.rs'
    p.write_text(state(p.read_text()))
    p = src / 'main.rs'
    p.write_text(loop(p.read_text()))
    p = src / 'app/tx.rs'
    p.write_text(tx(p.read_text()))
    p = src / ('drivers/fd6818b.rs' if b_chip else 'drivers/fd6818.rs')
    p.write_text(driver(p.read_text()))


if __name__ == '__main__':
    main()
