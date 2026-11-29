"""Offline native-inbox release gate; never confuses simulation with field evidence."""
from __future__ import annotations

from pathlib import Path
import hashlib
import subprocess
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import k6_firmware_readiness as readiness
from k6_build_identity import NOTE


def sample_cases():
    return {
        'keypad_inbox':{
            'passed':True,'initial':[1,1],'ack':[1,0],
            'dismissed':[0,0],'no_spi_mutations':True,
            'no_automatic_ack':True,'calls':{'local':[[1,1],[1,4]]}},
        'host_packet_failure':{
            'passed':True,'first_failure':[1,1],'after_repeat':[1,1],
            'after_success':[1,1],'after_rejection':[2,2],
            'notice_text':'MODEM UNAVAILABLE','no_spi_mutation':True},
        'api27_modules':{
            'passed':True,'scenarios':[
                {'scenario':name,'cpu_fault':None,
                 'return_code':{'host':42,'kiss':0,'api27':27,'afsk':0,
                                'serialstress':64,'afskburst':0}[name],
                 'main_stack_margin_from_bss':2624}
                for name in ('host','kiss','api27','afsk','serialstress','afskburst')]},
        'virtual_cable':{
            'passed':True,'designer_capability':True,
            'virtual_install':{'readback_match':True},
            'virtual_remove':{'directory_absent':True},
            'main_stack_margin_observed':2072,'cpu_fault':None},
    }


def test_all_required_simulator_cases_reject_missing_and_unsafe():
    cases=sample_cases()
    for name,result in cases.items():
        assert readiness.verify_case(name,result)['passed']
        with pytest.raises(ValueError):
            readiness.verify_case(name,{**result,'passed':False})
    bad={**cases['keypad_inbox'],'no_spi_mutations':False}
    with pytest.raises(ValueError,match='SPI'):
        readiness.verify_case('keypad_inbox',bad)
    bad={**cases['api27_modules'],'scenarios':cases['api27_modules']['scenarios'][:-1]}
    with pytest.raises(ValueError,match='six'):
        readiness.verify_case('api27_modules',bad)
    cases['api27_modules']['scenarios'][2]['main_stack_margin_from_bss']=511
    with pytest.raises(ValueError,match='margin'):
        readiness.verify_case('api27_modules',cases['api27_modules'])
    bad={**cases['virtual_cable'],'designer_capability':False}
    with pytest.raises(ValueError,match='Designer'):
        readiness.verify_case('virtual_cable',bad)


def test_exact_image_audit_with_fresh_simulated_results_is_not_release_ready(tmp_path,monkeypatch):
    image=tmp_path/'k6.bin'
    elf=tmp_path/'k6.elf';elf.write_bytes(b'fake-elf')
    raw=b'\xff'*64+NOTE+b'12345678'+b'\xff'*32
    image.write_bytes(raw)
    sha=hashlib.sha256(raw).hexdigest()
    expected=sample_cases()
    calls=[]
    monkeypatch.setattr(readiness.subprocess,'run',
        lambda cmd,**kw: (Path(cmd[-1]).write_bytes(raw),
                          subprocess.CompletedProcess(cmd,0))[1])
    gate=dict(allowed=True,native_inbox=True,mailbox_owner_count=1,
              resident_bytes=976,api27_callbacks=6,flash_bytes=len(raw),
              flash_free=readiness.IMAGE_LIMIT-len(raw),
              layout=dict(arena_bytes=11776,ram0_free=356,stack_reservation=5240))
    def runner(name,im,el):
        calls.append(name);return expected[name]
    result=readiness.audit(image,elf,sha,runner=runner,gate_fn=lambda *_:gate)
    assert calls==list(readiness.CASE_COMMANDS)
    assert result['simulator_qualified'] and not result['release_ready']
    assert result['build_id']==b'12345678'.hex()
    assert result['image_sha256']==sha
    assert len(result['physical_verification_required'])>=7
    assert 'signed modules or key identity' in result['not_proven_by_this_audit']


def test_stale_image_or_invalid_layout_rejected_before_simulation(tmp_path,monkeypatch):
    image=tmp_path/'k6.bin';image.write_bytes(b'\xff'*512)
    elf=tmp_path/'k6.elf';elf.write_bytes(b'fake')
    with pytest.raises(ValueError,match='checksum'):
        readiness.audit(image,elf,'0'*64,runner=lambda *a:None,gate_fn=lambda *a:None)
    with pytest.raises(ValueError,match='SHA-256'):
        readiness.audit(image,elf,'banana',runner=lambda *a:None,gate_fn=lambda *a:None)


def test_bad_default_case_name_and_native_gate_fail_closed():
    with pytest.raises(ValueError,match='Unknown'):
        readiness.verify_case('imaginary',{'passed':True})
    for entry in (
        {'passed':True,'designer_capability':True,
         'virtual_install':{'readback_match':False},
         'virtual_remove':{'directory_absent':True},
         'main_stack_margin_observed':1000},
        {'passed':True,'designer_capability':True,
         'virtual_install':{'readback_match':True},
         'virtual_remove':{'directory_absent':True},
         'main_stack_margin_observed':0},
    ):
        with pytest.raises(ValueError):
            readiness.verify_case('virtual_cable',entry)


def test_script_describes_no_flash_and_keeps_emulator_evidence_required():
    src=(ROOT/'tools/k6_firmware_readiness.py').read_text()
    assert 'release_ready' in src and "'hardware_qualified':False" in src
    assert 'llvm-objcopy' in src
    for name in ('k6_native_inbox_fullboard.py',
                 'k6_native_inbox_packet_failure_fullboard.py',
                 'k6_shared_api27_module_scenarios.py',
                 'k6_shared_api27_cable_scenarios.py'):
        assert name in src
    for forbidden in ('flash_radio(', 'open_port(', 'serial.Serial(', 'tx_on(', 'fl_prog('):
        assert forbidden not in src
