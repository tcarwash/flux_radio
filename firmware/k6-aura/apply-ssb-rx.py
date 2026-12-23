#!/usr/bin/env python3
"""K6_SSB_RX=1: receive settings that suit SSB and CW, instead of FM's.

In USB and CW mode only:
  * FD6818B: the 3 kHz audio low-pass stays on (REG_2B 0x0100; FM keeps 0x0300). rx_on() used to write
    FM's value on every tune. The FD6818 driver never turns that filter off.
  * the narrow channel filter below, whatever the VFO's W/N setting (REG_43)
  * the 55 Hz squelch-tail detector no longer mutes the audio
And in every mode, the STEP setting gains 10, 50, 100 and 500 Hz, after the old steps so that saved
step numbers keep their meaning.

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


def driver(s, b_chip):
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
    if b_chip:
        s = once(s, '        self.write_reg(syst, REG_AF_FILTER, AF_FILTER_RX_VALUE);\n',
                 '        self.write_reg(syst, REG_AF_FILTER, if rx_ssb() { 0x0100 } else { AF_FILTER_RX_VALUE });\n')
    return s


def radio(s):
    return once(s, 'if self.audio_open && self.fd6818.tail_detected(syst) && !self.monitor {',
                'if self.audio_open && !matches!(self.cfg.modulation, Modulation::Usb | Modulation::Cw)\n'
                '            && self.fd6818.tail_detected(syst) && !self.monitor {')


def steps(s):
    m = re.findall(r'const STEP_LIST_DECI_HZ: \[u32; 9\] = \[([^\]]*)\];', s)
    if len(m) != 1:
        raise SystemExit('apply-ssb-rx: the step list changed')
    return s.replace(f'const STEP_LIST_DECI_HZ: [u32; 9] = [{m[0]}];',
                     f'const STEP_LIST_DECI_HZ: [u32; 13] = [{m[0]}, 1, 5, 10, 50];')


def main():
    mode = os.getenv('K6_SSB_RX', '0')
    if mode not in ('0', '1'):
        raise SystemExit('K6_SSB_RX must be 0 or 1')
    if mode == '0':
        return
    src = Path(sys.argv[1]) / 'src'
    b_chip = 'fd6818b' in os.getenv('K6_AURA_FEATURES', '').split(',')
    p = src / ('drivers/fd6818b.rs' if b_chip else 'drivers/fd6818.rs')
    if 'static RX_SSB' in p.read_text():
        return  # the build script passes its patch list twice
    p.write_text(driver(p.read_text(), b_chip))
    for name, f in (('device/radio.rs', radio), ('app/mod.rs', steps)):
        p = src / name
        p.write_text(f(p.read_text()))


if __name__ == '__main__':
    main()
