#!/usr/bin/env python3
"""Capture the immutable linked-image results from the isolated K6 inbox run."""
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
BASE=Path('/storage5/dev/aura-native-inbox-copy-20261128/target/thumbv6m-none-eabi/release')
image=BASE/'aura-native-inbox.bin'
if not image.is_file() or image.stat().st_size!=121648:
    raise ValueError('expected 121648-byte audited native inbox image')
full=json.loads(Path('/tmp/flux-native-inbox-last.json').read_text())
modules=json.loads(Path('/tmp/native-inbox-module.json').read_text())
cable=json.loads(Path('/tmp/native-inbox-cable.json').read_text())
badge=json.loads(Path('/tmp/native-inbox-badge.json').read_text())
if not all(x['passed'] for x in (full,modules,cable,badge)):
    raise RuntimeError('not all simulator regressions passed')
if len(modules['scenarios'])!=6 or full['calls']['local']!=[[1,1],[1,4]]:
    raise RuntimeError('unexpected result or action dispatch')
if (full['initial'],full['opened'],full['ack'],full['dismissed'],full['returned'])!=(
    [1,1],[1,1],[1,0],[0,0],[0,0]):
    raise RuntimeError('bad resident counts')
if full['gate']['resident_bytes']!=976 or full['gate']['api27_callbacks']!=6:
    raise RuntimeError('resident or callback ABI changed')
data={
    'date':'2026-11-28','base_commit':'bba237d8',
    'scope':'opt-in native on-radio RAM inbox with no serial/modem callback',
    'image_bytes':image.stat().st_size,
    'image_sha256':hashlib.sha256(image.read_bytes()).hexdigest(),
    'flash_limit_bytes':122880,'flash_free_bytes':1232,
    'pre_inbox_bytes':119996,'native_inbox_flash_cost_bytes':1652,
    'build_flags':{'explicit_cfg':'k6_native_inbox',
                   'inline_threshold':12,'resident':'single C-owned API27',
                   'disabled_in_normal_builder':True},
    'linked_gate':full['gate'],
    'fullboard':{k:full[k] for k in (
        'passed','initial','opened','ack','dismissed','returned',
        'calls','no_automatic_ack','no_spi_mutations','no_real_RF_or_PTT',
        'no_physical_hardware','virtual_ms')},
    'other_module_regressions':{'passed':modules['passed'],
        'scenarios':[{k:s[k] for k in
            ('scenario','return_code','main_stack_margin_from_bss','cpu_fault')}
            for s in modules['scenarios']]},
    'cable_regressions':{'passed':cable['passed'],
        'protocol':cable['protocol'],
        'designer_capability':cable['designer_capability'],
        'virtual_install':cable['virtual_install'],
        'main_stack_margin':cable['main_stack_margin_observed']},
    'vfo_lcd':{'passed':badge['passed'],
        'low_battery_marker_pixels':badge['low_battery']['marker_pixel_count']},
    'tests':{'broad_passed':202,'broad_skipped':5,'last_smoke_passed':9},
    'not_yet_qualified':['real signed module isolation','power-cycle persistence',
        'OPEN/RECHECK operation authorization','Catalog privacy setting',
        'LED arbiter','real hardware ISR/PTT timing','production-build integration'],
    'unchanged':{'designer_native_renderer':True,'API28_31_sotto':True,
        'KUL2_read_permissions':True,'module_API27_callback_count':6,
        'no_real_radio_flash':True,'no_push':True}
}
p=ROOT/'docs/evidence/k6-native-notification-inbox-20261128.json'
p.parent.mkdir(parents=True,exist_ok=True)
p.write_text(json.dumps(data,indent=2)+'\n')
print('evidence',p,'bytes',p.stat().st_size)
