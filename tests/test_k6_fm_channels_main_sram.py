"""The broadcast-FM channel table overlay keeps native-FM builds inside RAM0."""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AURA = ROOT / 'firmware/k6-aura'
CFG = '#[cfg(not(k6_no_native_fm))]'

APP = f'''use crate::flash_map::{{self, addr, MAX_SATELLITES}};
pub struct App {{
    {CFG}
    fm_channels: [u16; flash_map::FM_CHANNEL_COUNT],
}}
impl App {{
    pub fn new() -> Self {{
        {CFG}
        let fm_channels = storage
            .load_fm_channels()
            .unwrap_or([flash_map::FM_CHANNEL_EMPTY; flash_map::FM_CHANNEL_COUNT]);
        Self {{
            {CFG}
            fm_channels,
        }}
    }}
}}
'''
FM = '''fn save(app: &mut App) {
            app.fm_channels[selected as usize] = app.fm.deci_mhz;
            let channels = app.fm_channels;
            app.storage.save_fm_channels(&channels);
}
'''


def run_overlay(tmp_path):
    shutil.copy(AURA / 'apply-fm-channels-main-sram.py', tmp_path)
    subprocess.run([sys.executable, str(tmp_path / 'apply-fm-channels-main-sram.py')], check=True)


def make_tree(tmp_path):
    src = tmp_path / 'build/aura-fd6818b-port/src/app'
    src.mkdir(parents=True)
    (src / 'mod.rs').write_text(APP)
    (src / 'fm.rs').write_text(FM)
    return src


def test_overlay_moves_table_and_is_idempotent(tmp_path):
    src = make_tree(tmp_path)
    run_overlay(tmp_path)
    first = (src / 'mod.rs').read_text(), (src / 'fm.rs').read_text()
    run_overlay(tmp_path)
    assert ((src / 'mod.rs').read_text(), (src / 'fm.rs').read_text()) == first
    app, fm = first
    assert CFG + '\n    fm_channels: FmChannels,' in app
    assert '[u16; flash_map::FM_CHANNEL_COUNT],\n}' not in app
    assert app.count('static mut FM_CHANNELS_STORE') == 1
    assert 'link_section' not in app.split('// flux: fm_channels in main SRAM')[1]
    assert 'let fm_channels = FmChannels::init(fm_channels);' in app
    assert 'let channels = *app.fm_channels;' in fm
    # Every new item stays out of FM-off (4-pack) builds.
    block = app.split('// flux: fm_channels in main SRAM\n')[1].split('\npub struct App')[0]
    items = [l for l in block.splitlines() if l.startswith(('static', 'pub(crate) struct', 'impl'))]
    lines = block.splitlines()
    assert items and all(lines[lines.index(i) - 1] == CFG for i in items)


def test_overlay_refuses_changed_anchor(tmp_path):
    src = make_tree(tmp_path)
    (src / 'fm.rs').write_text('fn save() {}\n')
    shutil.copy(AURA / 'apply-fm-channels-main-sram.py', tmp_path)
    r = subprocess.run([sys.executable, str(tmp_path / 'apply-fm-channels-main-sram.py')],
                       capture_output=True, text=True)
    assert r.returncode != 0 and 'fm_channels SRAM' in r.stderr


def test_build_runs_overlay_after_fm_state_gate():
    s = (AURA / 'build-fd6818b.sh').read_text()
    gate = s.index('apply-native-fm-state-gate.py')
    move = s.index('apply-fm-channels-main-sram.py')
    assert gate < move
