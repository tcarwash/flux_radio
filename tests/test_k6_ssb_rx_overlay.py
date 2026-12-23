"""The receive settings for USB and CW (firmware/k6-aura/apply-ssb-rx.py): on by default, on both K6 chips."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / 'firmware/k6-aura/apply-ssb-rx.py'

DRIVER = '''const REG_AF_OUT: u8 = 0x47;
        self.write_reg(syst, REG_IF_SEL, if_sel);
    pub fn rx_on(&mut self, syst: &mut SYST) {
        let prefix = self.state_on_prefix();
        self.write_reg(syst, REG_STATE, prefix);
        self.write_reg(syst, REG_STATE, STATE_RX_ON);
    }
'''
RADIO = 'if self.audio_open && self.fd6818.tail_detected(syst) && !self.monitor {\n'
STEPS = '''const STEP_LIST_DECI_HZ: [u32; 9] = [250, 500, 625, 1000, 1250, 2000, 2500, 5000, 10000];
const DEFAULT_STEP_INDEX: u8 = 3;
'''


def overlay():
    scope = {'__file__': str(OVERLAY), '__name__': 'overlay'}
    exec(compile(OVERLAY.read_text(), str(OVERLAY), 'exec'), scope)
    return scope


def tree(path, chip):
    for name, text in ((f'drivers/{chip}.rs', DRIVER), ('device/radio.rs', RADIO), ('app/mod.rs', STEPS)):
        (path / 'src' / name).parent.mkdir(parents=True, exist_ok=True)
        (path / 'src' / name).write_text(text)
    return path


@pytest.mark.parametrize('chip', ['fd6818b', 'fd6818'])
def test_on_by_default_and_safe_to_run_twice(tmp_path, monkeypatch, chip):
    monkeypatch.delenv('K6_SSB_RX', raising=False)
    monkeypatch.setenv('K6_AURA_FEATURES', 'spilib,fd6818b' if chip == 'fd6818b' else 'spilib')
    monkeypatch.setattr('sys.argv', ['apply-ssb-rx.py', str(tree(tmp_path, chip))])
    overlay()['main']()
    once = {p: p.read_text() for p in tmp_path.rglob('*.rs')}
    overlay()['main']()
    assert once == {p: p.read_text() for p in tmp_path.rglob('*.rs')}

    driver = (tmp_path / f'src/drivers/{chip}.rs').read_text()
    assert driver.index('BANDWIDTH_SSB); }') < driver.index('REG_STATE, prefix')
    assert 'Modulation::Usb | Modulation::Cw' in (tmp_path / 'src/device/radio.rs').read_text()


def test_off_switch(tmp_path, monkeypatch):
    monkeypatch.setenv('K6_SSB_RX', '0')
    monkeypatch.setattr('sys.argv', ['apply-ssb-rx.py', str(tree(tmp_path, 'fd6818b'))])
    overlay()['main']()
    assert (tmp_path / 'src/app/mod.rs').read_text() == STEPS


def test_steps_rise_and_a_restart_still_gives_10_khz():
    s = overlay()['steps'](STEPS)
    values = [int(v) for v in s[s.index('= [') + 3:s.index('];')].split(',')]
    assert values == sorted(values) and values[:4] == [1, 5, 10, 50] and len(values) == 13
    default = int(s[s.index('INDEX: u8 = ') + 12:].split(';')[0])
    assert values[default] == 1000                                            # in tens of Hz
