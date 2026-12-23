"""Fail-closed SRAM/flash feasibility for full native Inbox + Sotto."""
from pathlib import Path
import json
import pytest
from tools.k6_sotto_feature_preservation_gate import (
    FLASH_LIMIT,feasibility,matched_elf_image,FEATURES)

FULL={'arena_bytes':12800,'stack_reservation':4316,'ram0_free':356}
VOICE={'arena_bytes':14976,'stack_reservation':4160,'ram0_free':304}


def test_measured_full_base_designer_scan_data_inbox_cannot_fit_voice_arena():
    r=feasibility(FULL,122676,VOICE,76928)
    assert r['status']=='BLOCKED' and not r['flash_authorized']
    assert r['extra_arena_needed_bytes']==2176
    assert r['stack_if_only_arena_grows_bytes']==2140
    assert r['directly_available_stack_slack_bytes']==220
    assert r['stack_bytes_to_reclaim_for_full_features']==1956
    assert r['max_theoretical_ram0_relocation_bytes']==100
    assert r['minimum_unaccounted_sram_bytes_after_ideal_ram0_relocation']==1856
    assert r['full_feature_profile']['flash_headroom']==204
    assert r['flash_bytes_available_for_added_host_services_without_replacement']==0
    assert r['combined_full_feature_sotto_firmware_built'] is False
    assert set(FEATURES)==set(r['source_full_feature_set_required'])
    assert r['offline_voice_profile']['reduced_feature_scope']


def test_even_flash_optimized_full_ui_needs_new_resources():
    r=feasibility(FULL,122180,VOICE,76928)
    assert r['full_feature_profile']['flash_headroom']==700
    assert r['flash_bytes_available_for_added_host_services_without_replacement']==188
    assert r['status']=='BLOCKED'


def test_no_claim_that_a_standalone_voice_flash_differential_is_additive():
    r=feasibility(FULL,122676,VOICE,76928)
    assert r['incremental_combined_api28_31_flash_bytes'].startswith('not measured')
    assert not r['flash_authorized']
    assert not r['combined_full_feature_sotto_firmware_built']


def test_even_theoretical_fit_is_not_a_release_qualification():
    plenty={'arena_bytes':12800,'stack_reservation':7500,'ram0_free':384}
    voice={'arena_bytes':14976,'stack_reservation':4800,'ram0_free':384}
    r=feasibility(plenty,100000,voice,76000)
    assert r['status']=='NOT_QUALIFIED'
    assert r['flash_authorized'] is False


@pytest.mark.parametrize('badfull,badvoice,fb,vb',[
    ({'arena_bytes':14976,'stack_reservation':4200,'ram0_free':356},VOICE,122676,76928),
    (FULL,{'arena_bytes':12800,'stack_reservation':4160,'ram0_free':304},122676,76928),
    ({'arena_bytes':12800,'stack_reservation':True,'ram0_free':356},VOICE,122676,76928),
    (FULL,{'arena_bytes':14976,'stack_reservation':4160,'ram0_free':-1},122676,76928),
    (FULL,VOICE,0,76928),(FULL,VOICE,122676,122881),
    (FULL,VOICE,122676,False),
])
def test_refuses_untrusted_layout_or_image_size(badfull,badvoice,fb,vb):
    with pytest.raises(ValueError):feasibility(badfull,fb,badvoice,vb)


def test_no_silent_cross_elf_bytes_substitution(tmp_path):
    # A nonexistent/stale ELF must not produce an apparent fit report.
    with pytest.raises(FileNotFoundError):
        matched_elf_image(tmp_path/'unknown.elf',tmp_path/'unknown.bin')


def test_full_feature_contract_includes_user_critical_services():
    assert {'designer','scan','data','native_inbox','settings','catalog',
            'tim17_led','remote_ui','packed_library'}<=set(FEATURES)


def test_optimized_combined_host_without_inbox_has_only_stack_obstacle_but_no_parity():
    from tools.k6_sotto_feature_preservation_gate import candidate_assessment
    candidate={'arena_bytes':14976,'stack_reservation':3172,'ram0_free':256}
    r=candidate_assessment(candidate,121832,native_inbox_present=False)
    assert r['status']=='BLOCKED' and not r['flash_authorized']
    assert r['flash_headroom_bytes']==1048
    assert r['main_stack_shortfall_bytes']==924
    assert r['module_arena_bytes']==14976 and r['protected_ram0_free_bytes']==256
    assert len(r['problems'])==2
    assert any('stack' in msg for msg in r['problems'])
    assert any('Inbox' in msg for msg in r['problems'])


def test_unoptimized_combined_host_fails_flash_and_stack():
    from tools.k6_sotto_feature_preservation_gate import candidate_assessment
    r=candidate_assessment({'arena_bytes':14976,'stack_reservation':3172,
                            'ram0_free':256},123084,native_inbox_present=False)
    assert r['status']=='BLOCKED' and r['flash_headroom_bytes']==-204
    assert len(r['problems'])==3


def test_future_candidate_even_when_sizes_fit_has_no_flash_authority():
    from tools.k6_sotto_feature_preservation_gate import candidate_assessment
    r=candidate_assessment({'arena_bytes':14976,'stack_reservation':4500,
                            'ram0_free':352},120000,native_inbox_present=True)
    assert r['status']=='NOT_QUALIFIED'
    assert r['full_feature_parity_verified'] is False and r['flash_authorized'] is False


@pytest.mark.parametrize('broken,size,inbox',[(FULL,123000,False),
    ({'arena_bytes':14976,'stack_reservation':True,'ram0_free':300},121832,False),
    ({'arena_bytes':14976,'stack_reservation':4170,'ram0_free':300},0,False),
    ({'arena_bytes':14976,'stack_reservation':4170,'ram0_free':300},121832,1)])
def test_candidate_refuses_invalid_declaration_or_geometry(broken,size,inbox):
    from tools.k6_sotto_feature_preservation_gate import candidate_assessment
    if size==0 or type(inbox) is not bool or type(broken['stack_reservation']) is not int:
        with pytest.raises(ValueError):candidate_assessment(broken,size,native_inbox_present=inbox)
    else:
        result=candidate_assessment(broken,size,native_inbox_present=inbox)
        assert result['status']=='BLOCKED'


def test_refuse_mismatched_elf_and_supplied_firmware_image(monkeypatch,tmp_path):
    from tools.k6_sotto_feature_preservation_gate import matched_elf_image
    elf=tmp_path/'linked.elf';elf.write_bytes(b'ELF')
    image=tmp_path/'claimed.bin';image.write_bytes(b'ABCD')
    def isolated_link_extract(cmd,**kw):
        assert cmd[0]=='llvm-objcopy' and cmd[1:3]==['-O','binary']
        Path(cmd[-1]).write_bytes(b'NOT_THE_IMAGE')
    monkeypatch.setattr('tools.k6_sotto_feature_preservation_gate.subprocess.run',
                        isolated_link_extract)
    with pytest.raises(ValueError,match='does not match'):
        matched_elf_image(elf,image)
