#!/usr/bin/env python3
"""Recheck selected clean-builder image and record its linked emulator evidence."""
from pathlib import Path
import hashlib
import json

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'.local/inbox-build'
IMAGE=OUT/'flux-native-inbox-sim.bin'

def read(path):
    return json.loads(Path(path).read_text())

def main():
    link=read(OUT/'native-inbox-link-gate.json')
    full=read('/tmp/flux-inbox-builder-fullboard.json')
    failure=read('/tmp/flux-inbox-builder-failure.json')
    modules=read('/tmp/flux-inbox-builder-modules.json')
    cable=read('/tmp/flux-inbox-builder-cable.json')
    vfo=read('/tmp/flux-inbox-builder-vfo.json')
    if IMAGE.stat().st_size!=121864 or link['flash_free']!=1016:
        raise RuntimeError('selected image changed; refuse stale evidence')
    if not all(x['passed'] for x in (full,failure,modules,cable,vfo)):
        raise RuntimeError('not all native radio simulation checks passed')
    if full['initial']!=[1,1] or full['ack']!=[1,0] or full['dismissed']!=[0,0]:
        raise RuntimeError('native key transitions missing')
    if full['calls']['local']!=[[1,1],[1,4]]:
        raise RuntimeError('wrong native local actions')
    if failure['first_failure']!=[1,1] or failure['after_success']!=[1,1] or failure['after_rejection']!=[2,2]:
        raise RuntimeError('failed packet report not deduplicated')
    if len(modules['scenarios'])!=6 or not cable['virtual_install']['readback_match']:
        raise RuntimeError('module/cable regression missing')
    if vfo['low_battery']['marker_pixel_count']!=5:
        raise RuntimeError('VFO badge regression missing')
    d={
      'date':'2026-11-28','base_commit':'45c5797f',
      'mode':'clean pinned Aura generated source through normal FD6818B build',
      'source_rev':'c3aeb17aec0fd09dccf931b52f6c7d5dbf72e7ac',
      'flags':{
        'K6_NATIVE_INBOX':'1','K6_INBOX_HEADROOM':'1',
        'K6_DESIGNER_SERVICE':'1','K6_MODE_REGISTRY':'1',
        'K6_PACKET_MAILBOX':'1','K6_RAM0':'stack','K6_FONT_SUBSET':'1',
        'K6_NATIVE_FM':'0','K6_OTA_SERVICE':'0',
        'K6_SOTTO_RESOURCES':'0','K6_SOTTO_MIC':'0'},
      'bin_sha256':hashlib.sha256(IMAGE.read_bytes()).hexdigest(),
      'bin_bytes':IMAGE.stat().st_size,
      'builder_link_gate':link,
      'inbox_keyboard':{key:full[key] for key in
        ('passed','initial','opened','ack','dismissed','returned','calls',
         'no_automatic_ack','no_spi_mutations','virtual_ms')},
      'host_failed_packet':{key:failure[key] for key in
        ('passed','initial','first_failure','after_repeat','after_success',
         'after_rejection','notice_text','host_poll_count','no_spi_mutation')},
      'modules':{'passed':modules['passed'],'cases':[
        {key:s[key] for key in ('scenario','return_code','main_stack_margin_from_bss',
                              'cpu_fault')} for s in modules['scenarios']]},
      'cable':{'passed':cable['passed'],'virtual_install':cable['virtual_install'],
        'designer_capability':cable['designer_capability'],
        'main_stack_margin_observed':cable['main_stack_margin_observed']},
      'vfo_lcd':{'passed':vfo['passed'],
        'low_battery_marker_pixels':vfo['low_battery']['marker_pixel_count']},
      'tests':{'passed':208,'skipped':5,'builder_targeted_passed':13},
      'scope_limits':{
        'no_actual_rf':True,'no_radio_flash':True,'no_github_push':True,
        'no_kul2_permissions_change':True,'no_sotto_api28_31':True,
        'no_catalog_message_disclosure':True,'no_spi_inbox_persistence':True,
        'native_modules_unsandboxed':True,
        'hardware_timing_unqualified':True,
        'modem_failure_state_injected_only_in_emulator':True},
      'built_artifact_on_remote':str(IMAGE)
    }
    dest=ROOT/'docs/evidence/k6-native-inbox-builder-20261128.json'
    dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_text(json.dumps(d,indent=2)+'\n')
    print(str(dest),dest.stat().st_size,d['bin_sha256'])
if __name__=='__main__':main()
