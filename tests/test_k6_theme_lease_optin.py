"""Guardrails for the bench-only K6T theme-scoped read-lease overlay."""
from pathlib import Path
import ast
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from k6_theme_lease_probe import apply

def test_rejects_non_isolated_aurora_tree():
    with pytest.raises(ValueError,match='isolated'):
        apply(ROOT/'firmware/k6-aura/build/aura-fd6818b-port')

def test_lease_requires_real_signed_key_action_and_selected_theme():
    src=(ROOT/'tools/k6_theme_lease_probe.py').read_text()
    assert 'module_slot!=30 || action!=36' in src
    assert 'name!=b"K6NMDESIGNER SPI"' in src
    assert 'app.settings().theme_selection' in src
    assert 'crate::ui::designer::open_theme' in src
    assert 'payload>0x190000-base' in src
    assert 'DESIGNER_LEASE_NEXT' in src
    assert 'if scratch_end().saturating_sub(scratch)>=12' in src
    assert 'b[..4].fill(0)' in src
    assert 'mod_power_off_requested()' in src
    assert 'designer_lease_len=0' in src
    assert 'if addr<0x190000' in src
    assert 'n<=u32::from(c.designer_lease_len)' in src
    assert 'if unsafe{(*core::ptr::addr_of!(MOD_CTX)).designer_lease_len}!=0 {return -1;}' in src
    assert 'cable_begin()' in src
    # No new callback added to the shared module API. Sotto remains outside scope.
    assert 'src/app/pager.rs' in src and 'c/k6/k6_mod.h' not in src
    assert 'c/k6/k6_mod.h' not in src and 'pub struct K6Api' not in src
    assert 'k6_theme_read_lease' in src

def test_lease_helper_is_actionable_without_other_module_abi():
    a=(ROOT/'c/k6/mod/designer_lease_check.c').read_text()
    b=(ROOT/'c/k6/mod/designer_lease_spoof_probe.c').read_text()
    assert 'K6_MODULE_NAME("DESIGNER SPI")' in a
    assert 'K6_ACTION(36)' in a
    assert 'K6_ACTION(36)' in b
    assert 'K6_MODULE_NAME("NOT DESIGNER")' in b
    assert 'api->fl_read(slice.base-1,&probe,1)' in a
    assert 'api->fl_read(slice.base+slice.length,&probe,1)' in a
    assert 'THEME LEASE ESCAPE' in a
    assert 'api->fl_prog' not in a and 'api->fl_erase' not in a
    assert 'api->tx_on' not in a
    assert 'api->fl_prog' not in b and 'api->fl_erase' not in b
    from modem import k6mod
    code,entry=k6mod.build(str(ROOT/'c/k6/mod/designer_lease_check.c'))
    assert k6mod.module_name(code)=='DESIGNER SPI'
    assert entry>=16 and 2000<len(code)<6000

def test_overlay_rewrite_is_valid_and_fails_closed():
    source=(ROOT/'tools/k6_theme_lease_probe.py').read_text()
    ast.parse(source)
    assert 'work.name!="aura-theme-lease-copy-20261128"' in source
    assert 'if "DESIGNER_LEASE_NEXT" in s' in source
    assert 'if s.count(old)!=1' in source
    assert 'refusing outside approved isolated Aura copy' in source
    assert source.count('s=once(s,')>=9
