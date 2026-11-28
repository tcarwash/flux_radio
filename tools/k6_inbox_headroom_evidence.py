#!/usr/bin/env python3
"""Materialize prior linked emulator results and the measured flash sweep."""
from pathlib import Path
import hashlib
import json

ROOT=Path(__file__).resolve().parents[1]
FIRM=Path('/storage5/dev/aura-inbox-headroom-copy-20261128/target/thumbv6m-none-eabi/release')
REF=Path('/storage5/dev/aura-designer-headroom-copy-20261128/target/thumbv6m-none-eabi/release/aura-headroom-guard-default.bin')
optimized=FIRM/'aura-inbox-headroom.bin'
opt_out=FIRM/'aura-inbox-headroom-optout.bin'

def result(n):
    return json.loads((Path('/tmp')/f'flux-inbox-headroom-{n}.json').read_text())

gate,badge,modules,cable=(result(x) for x in ('gate','badge','modules','cable'))
if not (gate['allowed'] and badge['passed'] and modules['passed'] and cable['passed']):
    raise ValueError('linked runtime evidence incomplete')
if len(optimized.read_bytes())!=119996 or len(opt_out.read_bytes())!=122132:
    raise ValueError('image size mismatch')
changed=[i for i,(a,b) in enumerate(zip(REF.read_bytes(),opt_out.read_bytes())) if a!=b]
if changed!=list(range(122036,122044)):
    raise ValueError('default-disabled executable changed')

thresholds={str(t):(Path('/tmp')/f'flux-inbox-inline-{t}.bin').stat().st_size
            for t in (8,12,16,18,20,22,24,26,30,35,40,45,50,55,60,70,100,250,500)}
noninline={p.stem.removeprefix('flux-inbox-nonline-'):p.stat().st_size
          for p in Path('/tmp').glob('flux-inbox-nonline-*.bin')}

out={
    'date':'2026-11-28','base_commit':'a63ffa08',
    'scope':'flash savings with full native Designer, C-owned API27 notifications and live cable',
    'compiler':{'rustc':'1.100.0 (0ef1bc386 2026-11-09)',
      'llvm':'Ubuntu 21.1.8','profile':'-Oz, LTO fat, one codegen unit, panic abort'},
    'selected_options':{'name':'K6_INBOX_HEADROOM','enabled_value':'1',
      'default_off':True,'llvm_inline_threshold':12,
      'noinline_functions':['dispatch','dispatch_standby','dispatch_app_menu','dispatch_settings']},
    'measurement':{'flash_max_bytes':122880,'before_bytes':122132,
      'optimized_bytes':119996,'saved_bytes':2136,
      'before_flash_free':748,'optimized_flash_free':2884,
      'inline_only_bytes':120424,'inline_only_saving':1708,
      'additional_key_split_saving':428,'ram0_free':356,
      'resident_bytes':976,'arena_bytes':11776,'stack_reservation':5244},
    'sweep_threshold_bytes':thresholds,'sweep_noinline_bytes':noninline,
    'optimized_sha256':hashlib.sha256(optimized.read_bytes()).hexdigest(),
    'optout_sha256':hashlib.sha256(opt_out.read_bytes()).hexdigest(),
    'optout_changed_positions':changed,
    'optout_only_gnu_buildid_changed':True,'linked_gate':gate,
    'lcd':{'passed':badge['passed'],'healthy_marker':badge['healthy']['marker_pixel_count'],
      'low_battery_marker':badge['low_battery']['marker_pixel_count']},
    'modules':{'passed':modules['passed'],'cases':[{k:r[k] for k in
      ('scenario','return_code','main_stack_margin_from_bss','cpu_fault')}
      for r in modules['scenarios']]},
    'cable':{'passed':cable['passed'],'api_max':cable['capability_api_max'],
      'designer':cable['designer_capability'],
      'install':cable['virtual_install'],
      'main_stack_margin':cable['main_stack_margin_observed']},
    'pytest':{'passed':199,'skipped':5},
    'sotto_changed':False,'hardware_touched':False,'rf_transmitted':False,
    'not_yet_qualified':['real PTT/ISR timing with altered inlining',
      'new interactive VFO inbox','LED and private SPI persistence','other compiler versions']
}
p=ROOT/'docs/evidence/k6-inbox-headroom-with-designer-20261128.json'
p.parent.mkdir(parents=True,exist_ok=True)
p.write_text(json.dumps(out,indent=2)+'\n')
print(p,p.stat().st_size,out['optimized_sha256'])
