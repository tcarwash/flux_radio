#!/usr/bin/env python3
"""Receive settings that suit SSB and CW, instead of FM's. On unless K6_SSB_RX=0.

In USB and CW mode only:
  * the narrow channel filter below, whatever the VFO's W/N setting (REG_43). In USB it is also the
    audio filter: on the FD6818B audio stops near 3 kHz instead of 5 (docs/usb-default-20261223.md)
  * the 55 Hz squelch-tail detector no longer mutes the audio
And in every mode, the STEP setting gains 10, 50, 100 and 500 Hz, below the old steps. The radio does
not save the step, so the numbers may move; the step after a restart is still 10 kHz.

  apply-ssb-rx.py AURA_PORT
"""
import os
import re
import sys
from pathlib import Path

SSB_BANDWIDTH = 0x4048


def once(s, old, new):
    if s.count(old) != 1:
        raise SystemExit(f'apply-ssb-rx: expected one {old[:70]!r}, found {s.count(old)}')
    return s.replace(old, new)


def driver(s):
    s = once(s, 'const REG_AF_OUT: u8', f'''/// REG_43 in USB and CW mode
const BANDWIDTH_SSB: u16 = 0x{SSB_BANDWIDTH:04X};
/// The receiver is in USB or CW mode
static RX_SSB: core::sync::atomic::AtomicBool = core::sync::atomic::AtomicBool::new(false);
fn rx_ssb() -> bool {{
    RX_SSB.load(core::sync::atomic::Ordering::Relaxed)
}}

const REG_AF_OUT: u8''')
    s = once(s, '        self.write_reg(syst, REG_IF_SEL, if_sel);\n', '''        self.write_reg(syst, REG_IF_SEL, if_sel);
        RX_SSB.store(if_sel == IF_SEL_ZERO, core::sync::atomic::Ordering::Relaxed);
''')
    # in rx_on(), after set_wide_bandwidth(): transmit keeps the VFO's own setting
    old = '        self.write_reg(syst, REG_STATE, prefix);\n        self.write_reg(syst, REG_STATE, STATE_RX_ON);\n'
    s = once(s, old, '        if rx_ssb() { self.write_reg(syst, REG_BANDWIDTH, BANDWIDTH_SSB); }\n' + old)
    return s


def radio(s):
    return once(s, 'if self.audio_open && self.fd6818.tail_detected(syst) && !self.monitor {',
                'if self.audio_open && !matches!(self.cfg.modulation, Modulation::Usb | Modulation::Cw)\n'
                '            && self.fd6818.tail_detected(syst) && !self.monitor {')


def steps(s):
    m = re.findall(r'const STEP_LIST_DECI_HZ: \[u32; 9\] = \[([^\]]*)\];', s)
    if len(m) != 1:
        raise SystemExit('apply-ssb-rx: the step list changed')
    s = s.replace(f'const STEP_LIST_DECI_HZ: [u32; 9] = [{m[0]}];',
                  f'const STEP_LIST_DECI_HZ: [u32; 13] = [1, 5, 10, 50, {m[0]}];')
    return once(s, 'const DEFAULT_STEP_INDEX: u8 = 3;', 'const DEFAULT_STEP_INDEX: u8 = 7;')


def main():
    mode = os.getenv('K6_SSB_RX', '1')
    if mode not in ('0', '1'):
        raise SystemExit('K6_SSB_RX must be 0 or 1')
    if mode == '0':
        return
    src = Path(sys.argv[1]) / 'src'
    b_chip = 'fd6818b' in os.getenv('K6_AURA_FEATURES', '').split(',')
    p = src / ('drivers/fd6818b.rs' if b_chip else 'drivers/fd6818.rs')
    if 'static RX_SSB' in p.read_text():
        return  # the build script passes its patch list twice
    p.write_text(driver(p.read_text()))
    for name, f in (('device/radio.rs', radio), ('app/mod.rs', steps)):
        p = src / name
        p.write_text(f(p.read_text()))


if __name__ == '__main__':
    main()
