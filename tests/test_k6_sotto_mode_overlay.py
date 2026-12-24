"""Offline tests for K6_SOTTO_MODE=1 overlay (firmware/k6-aura/apply-sotto-mode.py)."""
import importlib.util
from pathlib import Path
import shutil
import pytest

OVERLAY = Path(__file__).resolve().parents[1] / 'firmware/k6-aura/apply-sotto-mode.py'
AURA_REF = Path('/storage5/dev/aura-inbox-builder-clean-v3-20261128/src')


def _load():
    spec = importlib.util.spec_from_file_location('apply_sotto_mode', OVERLAY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_default_off_is_noop(tmp_path, monkeypatch):
    mod = _load()
    monkeypatch.delenv('K6_SOTTO_MODE', raising=False)
    monkeypatch.setattr('sys.argv', ['apply-sotto-mode.py', str(tmp_path)])
    mod.main()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize('bad', ['2', 'true', 'yes'])
def test_invalid_env_rejected(tmp_path, monkeypatch, bad):
    mod = _load()
    monkeypatch.setenv('K6_SOTTO_MODE', bad)
    monkeypatch.setattr('sys.argv', ['apply-sotto-mode.py', str(tmp_path)])
    with pytest.raises(SystemExit, match='0 or 1'):
        mod.main()


@pytest.mark.skipif(not AURA_REF.exists(), reason='pinned Aura reference checkout not present')
def test_overlay_applies_cleanly_with_ssb_tx_and_is_idempotent(tmp_path, monkeypatch):
    src = tmp_path / 'src'
    for rel in (
        'drivers/fd6818b.rs',
        'app/convert.rs',
        'ui/standby.rs',
        'ui/spectrum.rs',
        'app/side_ops.rs',
        'app/pager.rs',
        'app/tx.rs',
        'app/mod.rs',
        'main.rs',
        'hal/txdog.rs',
    ):
        dst = src / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(AURA_REF / rel, dst)

    ssb_spec = importlib.util.spec_from_file_location(
        'apply_ssb_tx', OVERLAY.with_name('apply-ssb-tx.py')
    )
    ssb_mod = importlib.util.module_from_spec(ssb_spec)
    ssb_spec.loader.exec_module(ssb_mod)
    (src / 'app/pager.rs').write_text(ssb_mod.pager((src / 'app/pager.rs').read_text(), True))
    (src / 'app/tx.rs').write_text(ssb_mod.tx((src / 'app/tx.rs').read_text()))

    mod = _load()
    monkeypatch.setenv('K6_SOTTO_MODE', '1')
    monkeypatch.setenv('K6_AURA_FEATURES', 'fd6818b,spilib,lean,blowfang-host')
    monkeypatch.setattr('sys.argv', ['apply-sotto-mode.py', str(tmp_path)])
    mod.main()
    # Second call must be a no-op (build script runs patch list across passes).
    mod.main()

    drv = (src / 'drivers/fd6818b.rs').read_text()
    assert '    Cwf,\n    /// Sotto digital voice:' in drv
    assert 'Modulation::Fm | Modulation::Cwf | Modulation::Sotto => {}' in drv
    assert 'if !matches!(modulation, Modulation::Fm | Modulation::Cwf | Modulation::Sotto)' in drv

    conv = (src / 'app/convert.rs').read_text()
    assert '4 => Modulation::Cwf,\n        5 => Modulation::Sotto,' in conv
    assert 'Modulation::Cwf => 4,\n        Modulation::Sotto => 5,' in conv

    assert 'Modulation::Sotto => "SOTTO",' in (src / 'ui/standby.rs').read_text()
    assert 'Modulation::Sotto => "SOTTO",' in (src / 'ui/spectrum.rs').read_text()

    side = (src / 'app/side_ops.rs').read_text()
    assert 'super::pager::registered_mode_slot(app, 0x0102).is_some()' in side
    assert 'Modulation::Sotto => Modulation::Fm,' in side

    pager = (src / 'app/pager.rs').read_text()
    assert 'registered_mode_slot(app, want_id)' in pager
    assert 'crate::device::radio::Modulation::Sotto' in pager
    assert 'fn sotto_slot(' not in pager
    assert 'addr < 0x110000 || addr >= 0x200000' in pager         # the module's tables are in the library
    assert 'wr(NVIC_ICER, 1 << 19 | 1 << 22);' in (src / 'hal/txdog.rs').read_text()

    tx = (src / 'app/tx.rs').read_text()
    assert 'crate::device::radio::Modulation::Usb' in tx
    assert 'crate::device::radio::Modulation::Sotto' in tx


def test_rx_fallthrough_gated_on_sotto_modulation():
    mod = _load()
    sample = (
        'pub(super) fn poll(app: &mut App, syst: &mut SYST) {\n'
        '    #[cfg(all(feature = "fd6818b", not(k6_no_sotto)))]\n'
        '    {\n'
        '        #[cfg(feature = "spilib")]\n'
        '        poll_library_queue(app, syst);\n'
        '    }\n'
        '    // voice pager RX body\n'
        '}\n'
    )
    out = mod.pager(sample)
    assert 'if app.sides[app.master].cfg.modulation != crate::device::radio::Modulation::Sotto {' in out
    assert 'return;' in out
    assert '// voice pager RX body' in out
