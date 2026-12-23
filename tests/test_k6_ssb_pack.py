"""The ssb feature pack: resolution, targets, the module's band limits and its firmware overlay."""
import json
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT)]
import k6_install                                                              # noqa: E402
from k6_feature_packs import DEFAULT, for_target, resolve                      # noqa: E402
from k6_live_v2 import LIB_MAX                                                 # noqa: E402
from k6_pack_build import MODULE_CFLAGS, assemble                              # noqa: E402
from k6_pack_install import PackError, compatibility_report, verify_pack       # noqa: E402
from k6_pack_policy import POLICY, gate_environment, validate                  # noqa: E402
from k6_targets import check_packs_for_target                                  # noqa: E402
from modem import k6mod                                                        # noqa: E402

SPEC = json.loads(DEFAULT.read_text())
GATES = json.loads(POLICY.read_text())
MOD = ROOT / 'c/k6/mod'
OVERLAY = ROOT / 'firmware/k6-aura/apply-ssb-tx.py'
TABLES = {'fd6818b': 'ssb_usb_tables.h', 'fd6818': 'ssb_usb_tables_4819.h'}


def test_pack_brings_the_module_and_its_firmware_gate():
    validate(SPEC, GATES)
    plan = resolve(SPEC, ['scan', 'designer', 'data', 'ssb'])
    assert plan['modules'][-1] == 'ssb_usb' and 'ssb-tx' in plan['capabilities']
    assert gate_environment(plan, GATES)['K6_SSB_TX'] == '1'
    assert gate_environment(resolve(SPEC, ['base']), GATES)['K6_SSB_TX'] == '0'


def test_both_k6_chips_and_no_other_radio():
    for target in ('k6-fd6818b', 'k6-fd6818'):
        check_packs_for_target(target, ['base', 'ssb'])
    with pytest.raises(ValueError, match='ssb_tx'):
        check_packs_for_target('uv21-generic', ['base', 'ssb'])


def test_radio_without_ssb_is_refused_before_the_module_goes_in():
    lock = {'capabilities': ['module-loader', 'ssb-tx'], 'modules': []}
    record = lambda mask: k6_install.Cable.parse_capabilities(b'K6CP' + bytes([2, mask, 25, 0]) + bytes(range(1, 9)))
    assert compatibility_report(lock, record(1 | 16 | 128))['capabilities_match']
    assert compatibility_report(lock, record(1 | 16))['missing_capabilities'] == ['ssb-tx']


def test_pack_for_the_other_chip_needs_its_target_named(tmp_path):
    image = tmp_path / 'input.bin'
    image.write_bytes(b'firmware-test-fixture')
    plan = for_target(resolve(SPEC, ['ssb']), 'fd6818')
    assert plan['target'] == 'fd6818' and 'fd6818b' not in plan['cargo_features']

    def build(name, source, folder):
        (folder / 'module.bin').write_bytes(name.encode())
        (folder / 'manifest.json').write_text(json.dumps({'library': [
            {'id': f'org.blowfang.k6.{name}', 'file': 'module.bin', 'level': 7}]}))
    assemble(plan, tmp_path / 'pack', image, module_builder=build)
    with pytest.raises(PackError, match='--target k6-fd6818'):
        verify_pack(tmp_path / 'pack', SPEC, require_attested=False)
    for target in ('fd6818', 'any'):
        assert verify_pack(tmp_path / 'pack', SPEC, require_attested=False, target=target)['target'] == 'fd6818'
    with pytest.raises(PackError):
        verify_pack(tmp_path / 'pack', SPEC, require_attested=False, target='fd6818b')


@pytest.mark.parametrize('chip', TABLES)
def test_module_is_built_with_its_chips_tables(tmp_path, chip):
    k6_install.cmd_module_bundle(SimpleNamespace(source=str(MOD / 'ssb_usb.c'), id='org.blowfang.k6.ssb_usb', level=None,
        output=str(tmp_path), cflags=MODULE_CFLAGS.get((chip, 'ssb_usb'), [])), log=lambda *_: None)
    code = (tmp_path / 'module.bin').read_bytes()
    entry = json.loads((tmp_path / 'manifest.json').read_text())['library'][0]
    assert (entry['name'], entry['level']) == ('SSB USB', 7)          # what PTT in USB mode looks for
    tables = {c: re.search(r'sl_adv\[\] = \{([^}]*)\}', (MOD / t).read_text())[1] for c, t in TABLES.items()}
    for other, values in tables.items():
        assert (b''.join(int(v).to_bytes(2, 'little', signed=True) for v in values.split(',')) in code) == (other == chip)


@pytest.mark.parametrize('chip', TABLES)
def test_band_limits_keep_the_voice_inside_the_band(tmp_path, chip):
    source = (MOD / 'ssb_usb.c').read_text()
    macros = '\n'.join(re.findall(r'^#define SL_(?:UHF|BAND_OK|EDGE|FREQ_OK).*$', source, re.M))
    dials = [143999000, 144000000, 144003000, 146520000, 147997000, 147998000, 222000000, 419999000, 420002000, 420003000,
             432100000, 449997000, 449998000, 450000000, 462562500, 0]
    (tmp_path / 'b.c').write_text(f'#include <stdio.h>\n#include "{TABLES[chip]}"\n{macros}\nint main(void) {{\n'
        f'  static const unsigned f[] = {{{",".join(map(str, dials))}}};\n'
        '  for (unsigned i = 0; i < sizeof f / sizeof *f; i++) if (SL_FREQ_OK(f[i])) printf("%u ", f[i]);\n}\n')
    subprocess.run(['cc', f'-I{MOD}', str(tmp_path / 'b.c'), '-o', str(tmp_path / 'b')], check=True)
    allowed = [int(v) for v in subprocess.check_output([str(tmp_path / 'b')], text=True).split()]
    vhf = [144003000, 146520000, 147997000] if chip == 'fd6818b' else []
    assert allowed == vhf + [420003000, 432100000, 449997000]


def test_an_over_ends_before_the_firmware_cuts_a_module_off():
    assert '#define SL_SECONDS_X10 1190u' in (MOD / 'ssb_usb.c').read_text()


def overlay():
    scope = {'__file__': str(OVERLAY), '__name__': 'overlay'}
    exec(compile(OVERLAY.read_text(), str(OVERLAY), 'exec'), scope)
    return scope


PAGER = '''const MOD_GPIO: u8 = 0x33;
unsafe extern "C" fn mod_fd_write(reg: u8, value: u16) -> i32 {
    mod_tx_guard();
    let (app, syst) = unsafe { mod_ctx() };
}
unsafe extern "C" fn other() {
    disarm(app, syst);
}
unsafe extern "C" fn mod_tx_on(max_ms: u32) -> i32 {
    let ms = max_ms.clamp(1, MOD_TX_MAX_MS);
    let (app, syst) = unsafe { mod_ctx() };
    disarm(app, syst);
    app.radio.set_power(fd6818::Power::Low);
    app.radio.fd6818.load_power(&mut app.storage, hz, fd6818::Power::Low);
    let ok = app.radio.enter_tx(syst);
    app.radio.fd6818.reg_write(syst, 0x30, MOD_TX_STATE);
        c.tx = true;
}
unsafe extern "C" fn mod_tx_pa(on: i32) -> i32 {
    mod_tx_guard();
    if !unsafe { (*addr_of!(MOD_CTX)).tx } {
        return -1;
    }
}
unsafe extern "C" fn mod_tx_off() {
    app.radio.enter_rx(syst); // not end_tx: no roger tone
    let power = app.sides[app.master].cfg.power;
}
fn run_module(app: &mut App) {
    let gpio = app.radio.fd6818.reg_read(syst, MOD_GPIO);
    let t0 = uptime::now();
    unsafe {
        MOD_EXIT = 0;
            rx_hz: app.master_freq_hz(),
    }
}
fn poll_library_queue(app: &mut App) {
        lib_run(app, syst, slot);
}
'''


@pytest.mark.parametrize('b_chip', [True, False])
def test_firmware_checks_the_band_lock_before_keying(b_chip):
    s = overlay()['pager'](PAGER, b_chip)
    key = s[s.index('fn mod_tx_on('):s.index('fn mod_tx_off(')]
    check = key.index('if app.settings.tx_forbid || !lock.allows(hz - 3000) || !lock.allows(hz + 3000)')
    assert check < key.index('disarm(app, syst)') < key.index('enter_tx(syst)')
    assert 'if (v >> 8) as u8 > cap' in s                             # never above what FM uses
    assert ('144_000_000..=148_000_000' in s) == b_chip               # no 2 m PA curve for the 0x4819


def test_ssb_follows_the_vfo():
    s = overlay()['pager'](PAGER, True)
    key = s[s.index('fn mod_tx_on('):s.index('fn mod_tx_pa(')]
    # only a module that keys with the PA off gets more than Low
    assert 'let power = if quiet { app.sides[app.master].cfg.power } else { fd6818::Power::Low };' in key
    assert 'set_power(power)' in key and 'hz, power);' in key and 'app.settings.tot_seconds()' in key
    run = s[s.index('fn run_module('):]
    assert 'if app.ssb_tx { app.sides[app.master].cfg.tx_freq_hz } else { app.master_freq_hz() }' in run
    assert 'rx_hz: hz,' in run
    assert 'if !app.ssb_tx || app.radio.ptt_asserted()' in run          # PTT let go before the module began


def test_the_vfo_screen_shows_the_over():
    s = overlay()['state']('''    transmitting: bool,
            transmitting: false,
        self.transmitting || self.cw_tx_active
    }
''')
    assert 'self.transmitting || self.cw_tx_active || self.ssb_tx' in s


def test_ptt_in_usb_mode_never_falls_back_to_fm():
    source = '''        if app.settings.busy_lock && app.radio.rssi_open() {
            return;
        }
        app.watching = app.master;
'''
    s = overlay()['tx'](source)
    usb = s[s.index('Modulation::Usb'):s.index('app.watching')]
    assert 'app.tx_prohibited = !super::pager::ssb_ptt(app);\n            return;' in usb


def test_the_module_with_hiss_suppression_fits_a_slot():
    code, _ = k6mod.build(str(MOD / 'ssb_usb_quiet.c'))
    assert len(code) + 24 <= LIB_MAX
