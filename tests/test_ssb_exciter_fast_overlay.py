"""Static isolation and fail-closed gates of opt-in host fast-gain overlay.

These source-structural checks do NOT validate the timing of live SPI callbacks.
"""
import importlib.util
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=ROOT/'firmware/k6-aura/apply-ssb-exciter-fast-bench.py'
def load():
    spec=importlib.util.spec_from_file_location('ssb_exciter_fast',SCRIPT)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def test_fast_overlay_applies_only_on_strict_slow_source():
    generated=ROOT/'firmware/k6-aura/build/aura-fd6818b-port/src/app/pager.rs'
    if not generated.exists():pytest.skip('pinned generated rust checkout unavailable')
    baseline=generated.read_text()
    if 'ssb_exciter_fast_armed' in baseline:pytest.skip('generated source still in fast build mode')
    if 'ssb_exciter_policy::allowed' not in baseline:pytest.skip('generated source is a normal build, not the strict slow lab')
    mod=load()
    code=mod.apply(baseline)
    assert code.count('    ssb_exciter_fast_armed: false,')==3
    assert code.count('    ssb_exciter_fast_armed: bool,')==1
    assert 'if reg != 0x36 && reg != 0x70' in code
    assert 'core::ptr::read_volatile(addr_of!(LAST_SLOT)) == 30' in code
    assert '!unsafe { mod_power_off_requested() }' in code
    assert '&& crate::hal::txdog::ready()' in code
    assert 'c.ssb_exciter_shadow = value;' in code
    assert 'c.ssb_exciter_fast_count & 15' not in code # explicit volatile access
    assert 'ssb_exciter_fast_count } & 15 == 0' in code
    assert 'if unsafe { (*addr_of!(MOD_CTX)).ssb_exciter_dirty } {' in code
    with pytest.raises(ValueError,match='fast policy already present'):
        mod.apply(code)

def test_fast_mode_build_is_strictly_opt_in():
    script=SCRIPT.read_text()
    assert "K6_SSB_EXCITER_BENCH','0')!='1'" in script
    assert "K6_PA_BIAS_BENCH','0')!='0'" in script
    assert "K6_LIVE_SERIAL','0')!='1'" in script
    assert "K6_LEAN_TXDOG','0')!='1'" in script
    build=(ROOT/'tools/k6_build_ssb_exciter_fast_lab.sh').read_text()
    assert 'K6_SSB_EXCITER_FAST_BENCH=1' in build
    assert 'k6_build_ssb_exciter_lab.sh' in build
