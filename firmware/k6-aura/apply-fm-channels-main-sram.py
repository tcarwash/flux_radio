#!/usr/bin/env python3
"""Keep the 60-byte broadcast-FM channel table out of the RAM0 App slot.

Only matters when native FM is compiled in (non-Data packs).  The App lives in
`.ram0` (APP_SLOT); with native FM it left 220 B of RAM0 free, below the
256 B link-gate reserve.  The table moves to an ordinary main-SRAM static
behind a zero-sized `FmChannels` handle that derefs to `[u16; N]`, so the FM
code keeps indexing `app.fm_channels` unchanged.  Main SRAM has >1 KiB of
stack reservation above the 4096 B minimum in those builds.

FM-off builds (the full 4-pack) are unchanged: everything added here is gated
by `#[cfg(not(k6_no_native_fm))]`.  Idempotent; run after
apply-native-fm-state-gate.py.
"""
from pathlib import Path

root = Path(__file__).parent / 'build/aura-fd6818b-port/src'
CFG = '#[cfg(not(k6_no_native_fm))]'
MARK = '// flux: fm_channels in main SRAM'


def replace_once(path, old, new):
    s = path.read_text()
    if new in s:
        return
    if s.count(old) != 1:
        raise SystemExit(f'fm_channels SRAM: expected one {old!r} in {path.name}, found {s.count(old)}')
    path.write_text(s.replace(old, new, 1))


app = root / 'app/mod.rs'

# 1. Field type: zero-sized handle instead of the inline array.
replace_once(app,
             CFG + '\n    fm_channels: [u16; flash_map::FM_CHANNEL_COUNT],',
             CFG + '\n    fm_channels: FmChannels,')

# 2. Constructor: copy the loaded table into the static, keep the local name.
replace_once(app,
             '            .unwrap_or([flash_map::FM_CHANNEL_EMPTY; flash_map::FM_CHANNEL_COUNT]);\n',
             '            .unwrap_or([flash_map::FM_CHANNEL_EMPTY; flash_map::FM_CHANNEL_COUNT]);\n'
             '        ' + CFG + '\n'
             '        let fm_channels = FmChannels::init(fm_channels);\n')

# 3. The handle and its main-SRAM backing store.
s = app.read_text()
if MARK not in s:
    anchor = 'use crate::flash_map::{self, addr, MAX_SATELLITES};\n'
    if s.count(anchor) != 1:
        raise SystemExit('fm_channels SRAM: flash_map import anchor changed')
    block = f'''
{MARK}
{CFG}
static mut FM_CHANNELS_STORE: [u16; flash_map::FM_CHANNEL_COUNT] = [0; flash_map::FM_CHANNEL_COUNT];
{CFG}
pub(crate) struct FmChannels(());
{CFG}
impl FmChannels {{
    fn init(v: [u16; flash_map::FM_CHANNEL_COUNT]) -> Self {{
        // Single-threaded main loop only; no ISR touches the FM table.
        unsafe {{ *core::ptr::addr_of_mut!(FM_CHANNELS_STORE) = v; }}
        FmChannels(())
    }}
}}
{CFG}
impl core::ops::Deref for FmChannels {{
    type Target = [u16; flash_map::FM_CHANNEL_COUNT];
    fn deref(&self) -> &Self::Target {{ unsafe {{ &*core::ptr::addr_of!(FM_CHANNELS_STORE) }} }}
}}
{CFG}
impl core::ops::DerefMut for FmChannels {{
    fn deref_mut(&mut self) -> &mut Self::Target {{ unsafe {{ &mut *core::ptr::addr_of_mut!(FM_CHANNELS_STORE) }} }}
}}
'''
    app.write_text(s.replace(anchor, anchor + block, 1))

# 4. The one by-value copy of the table.
replace_once(root / 'app/fm.rs',
             '            let channels = app.fm_channels;\n',
             '            let channels = *app.fm_channels;\n')
