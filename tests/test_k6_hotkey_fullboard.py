"""Optional exact-build hardware-emulator regression for programmable keys."""
from __future__ import annotations
import os
from pathlib import Path
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from k6_hotkey_fullboard import exercise

def test_compiled_band_module_and_menu_paths():
    image=os.environ.get("K6_SIM_HOTKEY_IMAGE")
    elf=os.environ.get("K6_SIM_HOTKEY_ELF")
    if not image or not elf:
        pytest.skip("set both K6_SIM_HOTKEY_IMAGE and K6_SIM_HOTKEY_ELF for exact firmware test")
    result=exercise(Path(image),Path(elf))
    assert result["passed"]
    assert [row["case"] for row in result["cases"]]==[
        "band-default","band-scan","side1","menu","band-missing"]
    assert all(row["virtual_spi_unchanged"] for row in result["cases"])


def test_builder_keeps_default_surf_and_reachable_key_setting():
    aura=ROOT/"firmware/k6-aura"
    band=(aura/"apply-band-surf-shortcut.py").read_text()
    keys=(aura/"apply-module-key-actions.py").read_text()
    assert 'if raw == 9 {' in band
    assert 'keyfn::invoke(app, syst, keyfn::from_u8(raw))' in band
    assert 'item == SettingItem::BandShort && idx == 9' in keys
    assert 'key_module_label(32)==Some("SURF")' in keys
    assert 'super::pager::key_surf_present()' in keys
    assert '"UNAVAILABLE"' in keys
    assert 'pager::key_surf_present()' in band
    assert '(include_surf && v == 9 && super::pager::key_surf_present())' in keys
    assert 'item == SettingItem::BandShort)' in keys
    assert 'pager::key_module_present(raw)' in keys
