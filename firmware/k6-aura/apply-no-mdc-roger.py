#!/usr/bin/env python3
"""Remove unused MDC1200 roger burst, keep normal beep and modem functions.

Applies to the generated Aura checkout; rerunnable after standard overlays.
The persistent roger-tone byte is retained and legacy value 2 becomes OFF.
"""
from pathlib import Path
import re
import sys

work = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "build/aura-fd6818b-port"
src = work / "src"

def change(path, transform):
    p = src / path
    old = p.read_text()
    new = transform(old)
    if old != new:
        p.write_text(new)

def radio(s):
    s = re.sub(r'(?m)^    /// MDC1200 burst\n    Mdc1200,\n', '', s)
    s = re.sub(r'(?m)^            2 => RogerTone::Mdc1200,\n', '', s)
    s = re.sub(r'(?ms)^    fn play_mdc1200_tone\(&mut self, syst: &mut SYST\) \{\n.*?^    \}\n', '', s)
    s = re.sub(r'(?m)^            RogerTone::Mdc1200 => self\.play_mdc1200_tone\(syst\),\n', '', s)
    assert 'Mdc1200' not in s and 'play_mdc1200_tone' not in s
    return s

def settings_ops(s):
    s = s.replace('SettingItem::Roge => clamp_step(cur, up, 0, 2),',
                  'SettingItem::Roge => clamp_step(cur, up, 0, 1),')
    s = re.sub(r'(?m)^\s*2 => "MDC1200",\n', '', s)
    assert '"MDC1200"' not in s
    return s

def flashmap(s):
    s = s.replace('0 = off, 1 = roger beep, 2 = MDC1200 burst.',
                  '0 = off, 1 = roger beep. Legacy 2 means off.')
    s = s.replace('roger_tone: buf[10].min(2),',
                  'roger_tone: if buf[10] == 1 { 1 } else { 0 },')
    s = s.replace('buf[10] = self.roger_tone;',
                  'buf[10] = if self.roger_tone == 1 { 1 } else { 0 };')
    assert 'MDC1200 burst' not in s and 'roger_tone: buf[10].min(2)' not in s
    return s

def driver(s):
    s = re.sub(r'(?ms)^/// MDC1200 roger tone\n.*?^const MDC_TXDATA: \[u16; MDC_LEN\] = \[\n.*?^\];\n', '', s)
    s = re.sub(r'(?ms)^    pub fn enter_mdc1200_mode\(&mut self, syst: &mut SYST\) \{\n.*?^    \}\n\n    pub fn exit_mdc1200_mode\(&mut self, syst: &mut SYST\) \{\n.*?^    \}\n\n    /// Sends the fixed MDC1200 end-of-transmission burst and blocks until\n    /// the chip reports it sent \(or ~1s elapses without an ack\)\.\n    pub fn mdc1200_tone_tx\(&mut self, syst: &mut SYST\) \{\n.*?^    \}\n', '', s)
    assert 'MDC_PREAMBLE' not in s and 'mdc1200_tone_tx' not in s
    # FSK modem and DTMF both retain their own register paths.
    assert 'pub fn fsk_receive' in s
    return s

change('device/radio.rs',radio)
change('app/settings_ops.rs',settings_ops)
change('flash_map.rs',flashmap)
for path in ('drivers/fd6818.rs','drivers/fd6818b.rs'):
    change(path,driver)
print('Removed MDC1200 roger burst; legacy value 2 now maps to OFF')
