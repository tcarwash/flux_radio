#!/usr/bin/env python3
"""K6_SSB_TX=1: let a keyed module make SSB on the FD6818B or FD6818 (c/k6/mod/ssb_usb.c).

While the module transmitter is on (mod_tx_on: FCC 2 m / 70 cm only, factory Low, watchdog),
a module may also write REG_70, the mic converter's bit of REG_30, and REG_36, the PA word.
The PA target in REG_36 is clamped to the factory Low value the radio's calibration set for
this key-up, and the other fields stay within the codes factory Low uses. Writes are clocked
fast: live SSB needs two of them in every 250 us.

PTT in USB mode sends SSB or nothing: where the module can't run (another band, band lock, module
not installed, PTT over the cable) the radio says TX PROHIBITED instead of sending FM. A module that
keys with the PA off, as SSB USB does, also has to pass the radio's own band lock and TX setting.

  apply-ssb-tx.py AURA_PORT
"""
import os
import sys
from pathlib import Path

POLICY = '''/// The PA target factory Low set for this key-up: the most a module's SSB may ask for
static mut SSB_CAP: u8 = 0;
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
        // PA off, or driver <= 4, regulator <= 2 and the target no higher than factory Low
        let off = matches!(v, 0x22 | 0x1a | 0x12 | 0x0a | 0x02);
        if !off && !(v & 0xc0 == 0x80 && (v >> 3) & 7 <= 4 && v & 7 <= 2) { return Some(-1); }
        let cap = unsafe { SSB_CAP };
        if (v >> 8) as u8 > cap { v = (cap as u16) << 8 | v & 0xff; }
        unsafe { SSB_DIRTY = true };
    }
    app.radio.fd6818.reg_write_fast(reg, v);
    Some(0)
}

/// PTT in USB mode on 70 cm (and 2 m on the BK4829): run the SSB USB module from its library slot, as if from the menu.
/// It sees PTT held, sends that one over and returns to the radio.
pub(super) fn ssb_ptt(app: &mut App) -> bool {
    let hz = app.master_freq_hz();
    if !app.radio.ptt_asserted()
        || !((420_000_000..=450_000_000).contains(&hz) || (144_000_000..=148_000_000).contains(&hz))
        || !BandLock::from_u8(app.settings.band_lock).tx_ranges().allows(hz)
    {
        return false;
    }
    unsafe { CB_NOR = &mut app.storage.norflash as *mut _; }
    for slot in (0..KL_SLOTS as u8).rev() {
        let mut info = ffi::KlInfo::default();
        if unsafe { ffi::kl_info(slot as i32, &LIB_FL, &mut info) } == 0
            && info.level == 7
            && info.name == *b"SSB USB\\0\\0\\0\\0\\0"
        {
            queue_lib_run(slot);
            return true;
        }
    }
    false
}

const MOD_GPIO: u8 = 0x33;'''


# SSB is as wide as 3 kHz to a side of the dial (SL_EDGE in ssb_usb.c)
LOCK = '''    if quiet {
        let lock = BandLock::from_u8(app.settings.band_lock).tx_ranges();
        if app.settings.tx_forbid || !lock.allows(hz - 3000) || !lock.allows(hz + 3000) {
            return -1;
        }
    }
'''

# The module has no 2 m PA curve for the FD6818 yet, so 2 m is refused there.
RANGE_2M = ' || (144_000_000..=148_000_000).contains(&hz)'


def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'ssb tx anchor ({text.count(old)}): {old[:70]}')
    return text.replace(old, new)


# The FD6818 (0x4819, Orange) PA word: off is 0x7F, on has bits 7-6 set (factory Low 0xAAD7).
PA_4829 = '''        let off = matches!(v, 0x22 | 0x1a | 0x12 | 0x0a | 0x02);
        if !off && !(v & 0xc0 == 0x80 && (v >> 3) & 7 <= 4 && v & 7 <= 2) { return Some(-1); }
'''
PA_4819 = '''        let off = v == 0x7f;
        if !off && !(v & 0xc0 == 0xc0 && (v >> 3) & 7 <= 2) { return Some(-1); }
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
    key = '    let ok = app.radio.enter_tx(syst);\n'
    k = s.index(key, s.index('unsafe extern "C" fn mod_tx_on(max_ms: u32)'))
    s = s[:k] + '    app.radio.fd6818.ssb_quiet(quiet);\n' + key + '    app.radio.fd6818.ssb_quiet(false);\n' + s[k + len(key):]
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
    p = src / 'app/tx.rs'
    p.write_text(tx(p.read_text()))
    p = src / ('drivers/fd6818b.rs' if b_chip else 'drivers/fd6818.rs')
    p.write_text(driver(p.read_text()))


if __name__ == '__main__':
    main()
