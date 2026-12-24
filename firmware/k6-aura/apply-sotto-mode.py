#!/usr/bin/env python3
"""K6_SOTTO_MODE=1: add Sotto as a selectable VFO modulation when a SOTTO module is installed.

Follows the same pattern as apply-ssb-tx.py / apply-ssb-rx.py:
  * Adds Modulation::Sotto at the end of enum Modulation (raw value 5, preserving 0..4 for FM/AM/USB/CW/CWF).
  * Uses the FM RF path for demodulation/AFC while in Sotto mode (4800-baud FSK over FM).
  * Shows "SOTTO" in the standby/VFO and spectrum headers.
  * Steps Cwf -> Sotto -> Fm in MODE cycling ONLY when the API 26 mode registry validates an
    installed SOTTO provider (mode_id 0x0102 via pager::registered_mode_slot); otherwise stays
    Cwf -> Fm.
  * Routes PTT in Sotto mode through the same band-lock, TX-forbid, power, and watchdog/TOT checks
    as USB (returning TX PROHIBITED instead of falling back to FM when absent or disallowed).
  * Lets a module read the library, where the SOTTO module's tables are (c/k6/mod/sotto_voice.c).
  * Turns the module's TIM17 interrupt off with the transmit watchdog's own, before the vector table in RAM
    goes away: the watchdog may end an over at any time.

Default is K6_SOTTO_MODE=0 (no changes, 0 bytes added).

  apply-sotto-mode.py AURA_PORT
"""
import os
import sys
from pathlib import Path


def once(text, old, new):
    count = text.count(old)
    if count != 1:
        raise ValueError(f'sotto mode anchor ({count}): {old[:70]!r}')
    return text.replace(old, new)


def driver(s):
    s = once(
        s,
        '    Cwf,\n}\n',
        '    Cwf,\n    /// Sotto digital voice: FM/FSK RF path, TX via installed SOTTO module.\n    Sotto,\n}\n',
    )
    s = once(
        s,
        'Modulation::Fm | Modulation::Cwf => {}',
        'Modulation::Fm | Modulation::Cwf | Modulation::Sotto => {}',
    )
    s = once(
        s,
        'if !matches!(modulation, Modulation::Fm | Modulation::Cwf) {',
        'if !matches!(modulation, Modulation::Fm | Modulation::Cwf | Modulation::Sotto) {',
    )
    return s


def convert(s):
    s = once(
        s,
        '        4 => Modulation::Cwf,\n',
        '        4 => Modulation::Cwf,\n        5 => Modulation::Sotto,\n',
    )
    s = once(
        s,
        '        Modulation::Cwf => 4,\n',
        '        Modulation::Cwf => 4,\n        Modulation::Sotto => 5,\n',
    )
    return s


def standby_ui(s):
    return once(
        s,
        '        Modulation::Cwf => "CWF",\n',
        '        Modulation::Cwf => "CWF",\n        Modulation::Sotto => "SOTTO",\n',
    )


def spectrum_ui(s):
    return once(
        s,
        '        Modulation::Usb => "USB",\n',
        '        Modulation::Usb => "USB",\n        Modulation::Sotto => "SOTTO",\n',
    )


def side_ops(s):
    return once(
        s,
        '    let s = &mut app.sides[app.master];\n'
        '    s.cfg.modulation = match s.cfg.modulation {\n'
        '        Modulation::Fm => Modulation::Am,\n'
        '        Modulation::Am => Modulation::Usb,\n'
        '        Modulation::Usb => Modulation::Cw,\n'
        '        Modulation::Cw => Modulation::Cwf,\n'
        '        Modulation::Cwf => Modulation::Fm,\n'
        '    };\n',
        '    let cur = app.sides[app.master].cfg.modulation;\n'
        '    let next = match cur {\n'
        '        Modulation::Fm => Modulation::Am,\n'
        '        Modulation::Am => Modulation::Usb,\n'
        '        Modulation::Usb => Modulation::Cw,\n'
        '        Modulation::Cw => Modulation::Cwf,\n'
        '        Modulation::Cwf => {\n'
        '            if super::pager::registered_mode_slot(app, 0x0102).is_some() {\n'
        '                Modulation::Sotto\n'
        '            } else {\n'
        '                Modulation::Fm\n'
        '            }\n'
        '        }\n'
        '        Modulation::Sotto => Modulation::Fm,\n'
        '    };\n'
        '    app.sides[app.master].cfg.modulation = next;\n',
    )


def pager(s):
    if 'pub(super) fn ssb_ptt(' in s:
        # When K6_SSB_TX=1 is also applied, reuse ssb_ptt() with a single registry lookup.
        s = once(
            s,
            '        if let Some(slot) = registered_mode_slot(app, 0x0103) {',
            '        let want_id = if app.sides[app.master].cfg.modulation == crate::device::radio::Modulation::Sotto { 0x0102 } else { 0x0103 };\n'
            '        if let Some(slot) = registered_mode_slot(app, want_id) {',
        )
    # Gate the resident Sotto RX/playback fall-through (K6_SOTTO_SERVICE=1) on VFO mode == Sotto
    # so FM/AM/USB/CW/CWF stay untouched while switching to SOTTO enables voice RX automatically.
    rx_anchor = (
        '    #[cfg(all(feature = "fd6818b", not(k6_no_sotto)))]\n'
        '    {\n'
        '        #[cfg(feature = "spilib")]\n'
        '        poll_library_queue(app, syst);\n'
        '    }\n'
    )
    if rx_anchor in s:
        s = once(
            s,
            rx_anchor,
            rx_anchor
            + '    #[cfg(all(feature = "fd6818b", not(k6_no_sotto)))]\n'
            + '    if app.sides[app.master].cfg.modulation != crate::device::radio::Modulation::Sotto {\n'
            + '        return;\n'
            + '    }\n',
        )
    return s


def library_read(s):
    return once(
        s,
        '    if buf.is_null() || !live || addr < 0x190000 || addr >= 0x200000 || n > 0x200000 - addr {\n',
        '    if buf.is_null() || !live || addr < 0x110000 || addr >= 0x200000 || n > 0x200000 - addr {\n',
    )


def txdog(s):
    return once(s, '        wr(NVIC_ICER, 1 << 19);\n', '        wr(NVIC_ICER, 1 << 19 | 1 << 22);\n')


def tx(s):
    if 'app.sides[app.master].cfg.modulation == crate::device::radio::Modulation::Usb' in s:
        return once(
            s,
            'if app.sides[app.master].cfg.modulation == crate::device::radio::Modulation::Usb',
            'if matches!(\n'
            '            app.sides[app.master].cfg.modulation,\n'
            '            crate::device::radio::Modulation::Usb\n'
            '                | crate::device::radio::Modulation::Sotto\n'
            '        )',
        )
    return s


def main():
    mode = os.getenv('K6_SOTTO_MODE', '0')
    if mode not in ('0', '1'):
        raise SystemExit('K6_SOTTO_MODE must be 0 or 1')
    if mode == '0':
        return
    src = Path(sys.argv[1]) / 'src'
    b_chip = 'fd6818b' in os.getenv('K6_AURA_FEATURES', '').split(',')
    drv = src / ('drivers/fd6818b.rs' if b_chip else 'drivers/fd6818.rs')
    if '    Sotto,\n' in drv.read_text():
        return  # idempotent: build script runs patch list twice
    drv.write_text(driver(drv.read_text()))
    for rel, fn in (
        ('app/convert.rs', convert),
        ('ui/standby.rs', standby_ui),
        ('ui/spectrum.rs', spectrum_ui),
        ('app/side_ops.rs', side_ops),
        ('app/pager.rs', pager),
        ('app/pager.rs', library_read),
        ('hal/txdog.rs', txdog),
        ('app/tx.rs', tx),
    ):
        p = src / rel
        p.write_text(fn(p.read_text()))


if __name__ == '__main__':
    main()
