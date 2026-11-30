import json
from pathlib import Path
import pytest
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from k6_feature_packs import resolve

SPEC = json.loads((Path(__file__).resolve().parents[1] / 'config/k6-feature-packs.json').read_text())

def test_native_inbox_is_default_base_build_profile():
    from k6_pack_policy import POLICY, validate
    from k6_pack_build import inbox_enabled
    assert validate(SPEC, json.loads(POLICY.read_text()))
    assert 'Inbox' in SPEC['packs']['base']['description']
    for requested in (['base'], ['scan'], ['designer'], ['data'],
                      ['base', 'designer', 'scan', 'data']):
        plan = resolve(SPEC, requested)
        assert inbox_enabled(plan)
        assert not inbox_enabled(plan, no_inbox=True)
        # Inbox is a local radio screen, not a remotely attested module API.
        assert 'native-inbox' not in plan['capabilities']
    for special in (['ota'], ['sotto']):
        with pytest.raises(ValueError, match='--no-inbox'):
            inbox_enabled(resolve(SPEC, special))
    with pytest.raises(ValueError, match='--no-inbox'):
        inbox_enabled(resolve(SPEC, ['base']), iq=True)
    assert not inbox_enabled(resolve(SPEC, ['sotto']), no_inbox=True)


def test_scan_data_deduplicates_base():
    plan = resolve(SPEC, ['scan', 'data'])
    assert plan['packs'] == ['base', 'scan', 'data']
    assert plan['modules'] == ['surf', 'explore_scan', 'cardlink', 'fluxtnc']
    assert len(plan['cargo_features']) == len(set(plan['cargo_features']))

def test_unknown_and_unavailable_rejected():
    with pytest.raises(ValueError, match='unknown'):
        resolve(SPEC, ['missing'])

def test_sotto_pack_resolves_with_decoder_capability():
    from k6_pack_policy import POLICY, gate_environment, validate
    policy = json.loads(POLICY.read_text())
    validate(SPEC, policy)
    plan = resolve(SPEC, ['sotto'])
    assert plan['packs'] == ['base', 'sotto']
    assert 'sotto-decoder' in plan['capabilities']
    assert gate_environment(plan, policy)['K6_SOTTO_SERVICE'] == '1'
    assert gate_environment(resolve(SPEC, ['base']), policy)['K6_SOTTO_SERVICE'] == '0'

def test_cycles_rejected():
    spec = json.loads(json.dumps(SPEC))
    spec['packs']['base']['requires'] = ['scan']
    with pytest.raises(ValueError, match='cyclic'):
        resolve(spec, ['scan'])

def test_aprs_is_catalog_only_and_raw_data_is_optional():
    from k6_pack_policy import POLICY,gate_environment
    policy=json.loads(POLICY.read_text())
    base=resolve(SPEC,['base'])
    assert base['modules']==[]
    assert gate_environment(base,policy)['K6_FSK_RX_SERVICE']=='0'
    data=resolve(SPEC,['data'])
    assert data['modules']==['cardlink','fluxtnc']
    assert gate_environment(data,policy)['K6_FSK_RX_SERVICE']=='1'
    with pytest.raises(ValueError,match='unknown'):
        resolve(SPEC,['aprs'])

def test_tx_profile_is_explicit_and_defaults_to_ce():
    from k6_feature_packs import TX_PROFILES
    assert resolve(SPEC, ['base'])['tx_profile'] == 'ce'
    for name, profile in TX_PROFILES.items():
        assert resolve(SPEC, ['base'], tx_profile=name)['tx_profile'] == name
    with pytest.raises(ValueError, match='transmit profile'):
        resolve(SPEC, ['base'], tx_profile='outside-range')

def test_storage_profile_defaults_are_explicit():
    from k6_pack_policy import storage_environment
    for packs in (['base'],['data'],['ota'],['sotto']):
        gates=storage_environment(resolve(SPEC,packs))
        assert gates['K6_USER_STORE']==gates['K6_MEMORY_BANK']=='1'
        assert gates['K6_SERIAL_IQ']==gates['K6_IQ_PAGE']=='0' # unqualified experimental overlay
        assert gates['K6_LIVE_SERIAL']==gates['K6_REMOTE_UI']==gates['K6_LEAN_TXDOG']=='1'
        assert gates['K6_RAM0']=='stack'

def test_iq_base_capability():
    from k6_pack_policy import storage_environment
    assert storage_environment(resolve(SPEC,['base']),iq=True)['K6_SETTINGS_PAGE']=='1'
    with pytest.raises(ValueError):storage_environment(resolve(SPEC,['data','ota']),iq=True)
    gates=storage_environment(resolve(SPEC,['data']),iq=True)
    assert gates['K6_MEMORY_BANK']==gates['K6_SERIAL_IQ']==gates['K6_IQ_PAGE']=='1'
    assert gates['K6_LIVE_SERIAL']==gates['K6_REMOTE_UI']==gates['K6_USER_STORE']=='1'
    assert gates['K6_RAM0']=='stack'

@pytest.mark.parametrize("iq,used", [(False,119360),(True,122112)])
def test_merged_four_pack_flash_reference(iq,used):
    from k6_flash_estimate import estimate
    plan=resolve(SPEC,['scan','designer','data'])
    plan['iq']=iq
    result=estimate(plan)
    assert result['used']==used
    assert result['remaining']==122880-used
    assert result['allowed'] and result['build_allowed']
    assert result['measured_profile']
