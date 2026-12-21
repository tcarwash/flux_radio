#!/usr/bin/env python3
"""Remove unreachable broadcast-FM UI/App state only when native FM is off.

The CPS FM-channel record format stays in Base regardless of this compile gate.
The normal FM-on Scan build is completely unchanged.
"""
from pathlib import Path

root=Path(__file__).parent/'build/aura-fd6818b-port/src'
attr='#[cfg(not(k6_no_native_fm))]'
MOVED={'    fm_channels: [u16; flash_map::FM_CHANNEL_COUNT],': '    fm_channels: FmChannels,'}

def gate(filename, anchor):
    p=root/filename
    s=p.read_text()
    assert anchor.count('\n')==0
    indent=anchor[:len(anchor)-len(anchor.lstrip())]
    guarded=indent+attr+'\n'+anchor
    if guarded in s:
        return
    # apply-fm-channels-main-sram.py retypes this field on a reused tree.
    moved=MOVED.get(anchor)
    if moved and indent+attr+'\n'+moved in s:
        return
    if s.splitlines().count(anchor) != 1:
        raise SystemExit(f'FM state: expected one anchor {filename}: {anchor!r}, found {s.splitlines().count(anchor)}')
    p.write_text(s.replace(anchor,guarded,1))

for line in (
    'mod fm;',
    '    fm: fm::FmState,',
    "    fm_radio: FmRadio<'static>,",
    '    fm_channels: [u16; flash_map::FM_CHANNEL_COUNT],',
    '        let fm_channels = storage',
    '            fm: fm::FmState::new(),',
    '            fm_radio,',
    '            fm_channels,',
):
    gate('app/mod.rs',line)
for function in ('poll_fm','fm_deci_mhz','fm_is_channel_mode','fm_channel_index',
                 'fm_is_seeking','fm_rssi','fm_save_picker_selected',
                 'fm_channel_freq_at','fm_input_len','fm_input_digit'):
    p=root/'app/mod.rs'; s=p.read_text()
    matches=[line for line in s.splitlines() if line.startswith('    pub fn '+function+'(')]
    if len(matches)!=1: raise SystemExit('FM state: missing method '+function)
    gate('app/mod.rs', matches[0])
for path in ('ui/mod.rs','app/keys.rs'):
    gate(path,'mod fm;' if path=='ui/mod.rs' else 'use super::fm;')
gate('ui/mod.rs','use fm::draw_fm;')
p=root/'app/keyfn.rs';s=p.read_text()
old='use super::{fm, scan, App};'
new='use super::{scan, App};\n'+attr+'\nuse super::fm;'
if old in s:
    if s.count(old)!=1: raise SystemExit('FM import repeated')
    p.write_text(s.replace(old,new))
elif new in s:
    pass
else:
    # The preceding budget patcher strips a previous cfg annotation before
    # normalizing the generated tree; restore it on every build.
    stripped='use super::{scan, App};\nuse super::fm;'
    if s.count(stripped)!=1: raise SystemExit('FM keyfn import anchor changed')
    p.write_text(s.replace(stripped,new))
