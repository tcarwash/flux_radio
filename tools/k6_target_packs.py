#!/usr/bin/env python3
"""Shared K6 feature-pack contract, then thin per-RF-hardware capability gate.

The pack names, dependencies, module ABI, feature flags and service gates come
from existing k6_feature_packs/k6_pack_policy. Hardware availability is a
separate board property: a disabled driver doesn't redefine a pack.
"""
from __future__ import annotations
import json
from pathlib import Path
from k6_feature_packs import resolve, DEFAULT as PACK_SPEC, DEFAULT_THEME, DEFAULT_TX_PROFILE
from k6_pack_policy import POLICY, validate, gate_environment

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ROOT / 'config/k6-hardware-pack-support.json'


def describe(target, selected=('base',), *, theme=DEFAULT_THEME, tx_profile=DEFAULT_TX_PROFILE, enforce=False):
    matrix=json.loads(TARGETS.read_text())
    if matrix['format']!=1 or matrix['shared_pack_spec']!='config/k6-feature-packs.json':
        raise ValueError('unrecognized K6 pack matrix/spec version')
    boards=matrix['targets']
    if target not in boards:
        raise ValueError(f'unknown K6 target: {target}')
    spec=json.loads(PACK_SPEC.read_text())
    policy=json.loads(POLICY.read_text())
    validate(spec,policy)
    plan=resolve(spec,selected,theme,tx_profile)
    board=boards[target]
    known=set(spec['packs'])
    allowed=set(board['supported_packs'])
    blocked=set(board.get('blocked_packs',{}))
    if allowed | blocked != known or allowed & blocked:
        raise ValueError(f'{target}: incomplete/overlapping hardware pack support')
    denied={name:board['blocked_packs'][name] for name in plan['packs'] if name in blocked}
    if enforce and denied:
        raise ValueError('unsupported original-chip pack services: '+ '; '.join(f'{k}: {v}' for k,v in denied.items()))
    features=list(plan['cargo_features'])
    # The FD6818B feature in the shared Base manifest is a chipset selector,
    # not a hardware-agnostic service. Only change that one selector.
    if 'fd6818b' not in features:
        raise ValueError('shared Base pack no longer carries expected driver selector')
    features.remove('fd6818b')
    if board['rf_driver_cargo_feature']:
        features.append(board['rf_driver_cargo_feature'])
    effective={**plan,'target':target,'shared_pack_target':plan['target'],
               'cargo_features':features,'blocked_requested_packs':denied,
               'pack_availability':{n:{'available':n in allowed,'reason':board.get('blocked_packs',{}).get(n)} for n in spec['packs']},
               'hardware':board}
    environment=gate_environment(plan,policy)
    if target=='k6-fd6818':
        # The storage and RF operational fences are independent of pack IDs.
        environment.update(K6_NATIVE_FM='0',K6_FD6818_STOCK_PRESERVE='1',
                           K6_FD6818_FLUX_STORAGE='1',
                           K6_USER_STORE='1',K6_MEMORY_BANK='1',K6_SYSTEM_INSTALL='0',
                           K6_CHANNEL_PAGE='0',K6_SETTINGS_PAGE='0',K6_IQ_PAGE='0',
                           K6_SERIAL_IQ='0',K6_SERIAL_LAB='0',K6_SERIAL_TRANSPORT='1',
                           K6_CONFIG_FSK='0',K6_MOD_KEY_FILE='',
                           K6_FD6818_RX_ONLY_DATA=('1' if 'data' in plan['packs'] else '0'))
    effective['build_allowed']=not bool(denied)
    # A rejected selection is an informative plan, never an executable set
    # of service flags (e.g. unsafe FSK/OTA=1 on the original chip).
    effective['build_environment']=environment if not denied else None
    if target=='k6-fd6818':
        effective['module_install']='KUL2 enabled in 0x110000..0x190000; install after first-boot conversion'
        # Card Link expects full TX, PXK6 card storage, and API 24.
        # None is enabled by the original-chip RX-only Data research profile.
        blocked_modules={'cardlink'}
        effective['modules_pending_install']=[m for m in plan['modules'] if m not in blocked_modules] if not denied else []
        effective['modules_blocked']=[m for m in plan['modules'] if m in blocked_modules or denied]
        effective['data_profile']='rx-only-fsk-1200-16-byte' if 'data' in plan['packs'] else 'disabled'
        effective['data_tx_allowed']=False
        effective['modules']=[]
    effective['hardware_flash_allowed']=target=='k6-fd6818b'
    effective['module_install_allowed']=True
    return effective


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--target',required=True,choices=['k6-fd6818b','k6-fd6818'])
    p.add_argument('packs',nargs='+')
    p.add_argument('--enforce',action='store_true')
    a=p.parse_args()
    print(json.dumps(describe(a.target,a.packs,enforce=a.enforce),indent=2))
