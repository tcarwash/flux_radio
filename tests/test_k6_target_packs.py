"""K6 variants share the same pack graph, while RF capabilities gate deployment."""
import json
import sys
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from k6_target_packs import describe, TARGETS
from k6_feature_packs import resolve, DEFAULT
from k6_pack_policy import gate_environment, POLICY


def test_all_pack_names_and_dependencies_are_shared():
    spec=json.loads(DEFAULT.read_text())
    p1=describe('k6-fd6818',['scan','designer'])
    p2=describe('k6-fd6818b',['scan','designer'])
    for key in ('packs','capabilities','theme','tx_profile'):
        assert p1[key]==p2[key]
    assert p1['packs']==['base','scan','designer']
    assert p1['pack_availability'].keys()==p2['pack_availability'].keys()==spec['packs'].keys()
    assert p1['shared_pack_target']==p2['shared_pack_target']=='fd6818b'
    assert set(p1['cargo_features']) ^ set(p2['cargo_features'])=={'fd6818b'}
    assert p1['modules_pending_install']==['surf','explore_scan']
    assert p1['modules']==[] and p1['module_install_allowed'] is True
    assert p2['modules']==['surf','explore_scan']


@pytest.mark.parametrize('name,env',[
 ('base',{'K6_SCAN_SERVICE':'0','K6_DESIGNER_SERVICE':'0'}),
 ('scan',{'K6_SCAN_SERVICE':'1','K6_DESIGNER_SERVICE':'0'}),
 ('designer',{'K6_SCAN_SERVICE':'0','K6_DESIGNER_SERVICE':'1'}),
])
def test_original_chip_inherits_shared_pack_service_gates(name,env):
    p=describe('k6-fd6818',[name],enforce=True)
    for k,v in env.items():assert p['build_environment'][k]==v
    assert p['build_environment']['K6_NATIVE_FM']=='0'
    assert p['build_environment']['K6_FD6818_STOCK_PRESERVE']=='1'
    assert p['build_environment']['K6_USER_STORE']=='1'
    assert p['build_environment']['K6_MEMORY_BANK']=='1'
    assert p['build_environment']['K6_FD6818_FLUX_STORAGE']=='1'
    assert p['build_environment']['K6_OTA_SERVICE']=='0'
    assert p['hardware_flash_allowed'] is False


@pytest.mark.parametrize('name', ['sotto','ota'])
def test_unvalidated_services_are_known_but_not_compilable(name):
    plan=describe('k6-fd6818',[name],enforce=False)
    assert name in plan['pack_availability']
    assert not plan['pack_availability'][name]['available']
    assert name in plan['blocked_requested_packs']
    assert plan['build_allowed'] is False
    assert plan['build_environment'] is None
    with pytest.raises(ValueError,match=name):
        describe('k6-fd6818',[name],enforce=True)
    assert describe('k6-fd6818b',[name],enforce=True)['blocked_requested_packs']=={}




def test_original_chip_data_uses_same_pack_and_receive_only_implementation():
    plan=describe('k6-fd6818',['scan','designer','data'],enforce=True)
    assert plan['packs']==describe('k6-fd6818b',['scan','designer','data'])['packs']
    assert plan['build_allowed'] is True
    assert plan['build_environment']['K6_FSK_RX_SERVICE']=='1'
    assert plan['build_environment']['K6_FD6818_RX_ONLY_DATA']=='1'
    assert plan['build_environment']['K6_CONFIG_FSK']=='0'
    assert plan['hardware_flash_allowed'] is False
    assert plan['data_tx_allowed'] is False
    assert 'cardlink' in plan['modules_blocked']
    assert 'cardlink' not in plan['modules_pending_install']
    assert 'surf' in plan['modules_pending_install']
    assert describe('k6-fd6818',['base'])['build_environment']['K6_FD6818_RX_ONLY_DATA']=='0'

def test_pack_matrix_is_total_and_does_not_modify_canonical_spec():
    matrix=json.loads(TARGETS.read_text())
    spec=json.loads(DEFAULT.read_text())
    assert matrix['shared_pack_spec']=='config/k6-feature-packs.json'
    assert spec['target']=='fd6818b'
    for board in matrix['targets'].values():
        assert set(board['supported_packs']) | set(board.get('blocked_packs',{}))==set(spec['packs'])


def test_shared_theme_validation_is_inherited():
    assert describe('k6-fd6818',['designer'],theme='classic',enforce=True)['theme']=='classic'
    with pytest.raises(ValueError,match='theme'):
        describe('k6-fd6818',['base'],theme='invalid-theme',enforce=True)
