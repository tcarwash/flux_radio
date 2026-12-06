"""Pure regression gates for the instrumented linked KUL2 lookup stack."""
import pytest
from tools.k6_sotto_voice_module_smoke_arm_gate import qualify_packed_callback_stack


def observation(low,*,present=True):
    d={'post_boot_tb_invalidated':True,
       'callback_page_bottom':'0x20001048',
       'calls':{'kl_locate':1,'k6_crc32':3},
       'min_sp':{'kl_locate':0x200013e0,'k6_crc32':low}}
    if present:
        d['calls']['ku_locate_ro']=1
        d['min_sp']['ku_locate_ro']=low+16
    return d


def test_passes_real_v13_624_byte_minimum():
    d=observation(0x200012b8)
    assert qualify_packed_callback_stack(d)==624
    assert d['kul2_lookup_stack_pass']


def test_refuses_v12_stack_underflow():
    d=observation(0x20000ed8)
    with pytest.raises(RuntimeError,match='callback stack margin'):
        qualify_packed_callback_stack(d)
    assert d['kul2_lookup_stack_margin_bytes']==-368
    assert not d['kul2_lookup_stack_pass']


def test_refuses_old_caller_without_small_stack_lookup():
    with pytest.raises(RuntimeError,match='not executed'):
        qualify_packed_callback_stack(observation(0x200012b8,present=False))


def test_refuses_no_translation_cache_invalidation():
    d=observation(0x200012b8)
    d['post_boot_tb_invalidated']=False
    with pytest.raises(RuntimeError,match='not instrumented'):
        qualify_packed_callback_stack(d)


def test_refuses_later_regression_below_floor():
    with pytest.raises(RuntimeError,match='below 256 B floor'):
        qualify_packed_callback_stack(observation(0x20001108))


def test_bounded_sustained_pdm_fixture_repeats_exactly():
    from tools.k6_sotto_voice_module_smoke_arm_gate import sustained_fixture_groups
    from tools.k6_sotto_voice_continuous_arm_gate import fixture_groups
    single=fixture_groups()
    assert len(single)==4096
    assert sustained_fixture_groups(512)==single
    assert sustained_fixture_groups(1024)==single*2
    assert len(sustained_fixture_groups(2048))==2048*8
    assert len(sustained_fixture_groups(32768))==32768*8
    with pytest.raises(ValueError):sustained_fixture_groups(32769)
    with pytest.raises(ValueError):sustained_fixture_groups(0)
