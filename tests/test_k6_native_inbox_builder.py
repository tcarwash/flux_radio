"""Opt-in native inbox builder, native C state bridge, and fail-closed gates."""
from __future__ import annotations
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from k6_native_inbox_link_gate import gate

BUILDER=ROOT/'firmware/k6-aura/build-fd6818b.sh'
INSTALL=ROOT/'firmware/k6-aura/apply-native-inbox-build.py'

def installer():
    spec=importlib.util.spec_from_file_location('native_inbox_builder',INSTALL)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def test_default_native_inbox_and_abi_gates_before_build():
    shell=BUILDER.read_text()
    assert 'K6_NATIVE_INBOX=${K6_NATIVE_INBOX:-1}' in shell
    assert 'case "$K6_NATIVE_INBOX" in' in shell
    for required in ('K6_INBOX_HEADROOM','K6_MODE_REGISTRY',
                     'K6_PACKET_MAILBOX','K6_RAM0',
                     'K6_FONT_SUBSET','K6_SOTTO_RESOURCES',
                     'K6_INBOX_TIM17_PWM','K6_C_LTO',
                     'K6_GLYPH_PAGE_SHARE_OPT'):
        assert required in shell
    assert 'python3 "$HERE/apply-native-inbox-build.py" "$WORK"' in shell
    assert '--cfg k6_shared_resident --cfg k6_shared_vfo_badge --cfg k6_native_inbox' in shell
    assert 'tools/k6_native_inbox_link_gate.py' in shell
    assert shell.count('$PACK_CFG$INBOX_RUSTFLAGS')==2
    subprocess.run(['sh','-n',str(BUILDER)],check=True)

def test_main_integration_targets_normal_main_not_pager_only(tmp_path):
    mod=installer()
    source=tmp_path/'src/main.rs'
    source.parent.mkdir()
    source.write_text('''
    // pager-only body: no native hook here
        let mut scheduler = scheduler::Scheduler::new();
        let due = scheduler.tick();
    // scheduler + main loop
    let mut scheduler = scheduler::Scheduler::new();
    let mut applied_contrast: u8 = u8::MAX;
    loop {
        let due = scheduler.tick();
        #[cfg(k6_live_serial)]
        cps::live::poll_ptt(&mut app,&mut cp.SYST);
        if due.every_500ms {
            app.poll_battery();
        }
    }
''')
    before=source.read_text()
    mod.patch_main(tmp_path)
    integrated=source.read_text()
    assert integrated.count('k6_shared_probe_init()')==2 # extern + invocation
    assert integrated.count('k6_shared_probe_packet_failure()')==2
    assert integrated.count('K6_NATIVE_INBOX_RESIDENT_BEGIN')==1
    assert integrated.index('K6_NATIVE_INBOX_RESIDENT_BEGIN')>integrated.index('pager-only body')
    assert integrated.count('#[cfg(k6_native_inbox)]')==4
    mod.patch_main(tmp_path)
    assert source.read_text()==integrated
    assert before!=integrated

def test_main_rejects_foreign_unguarded_resident_or_missing_anchor(tmp_path):
    m=installer()
    p=tmp_path/'src/main.rs';p.parent.mkdir()
    p.write_text('fn k6_shared_probe_init() {}\n')
    with pytest.raises(ValueError,match='foreign/unguarded'):
        m.patch_main(tmp_path)
    p.write_text('irrelevant source\n')
    with pytest.raises(ValueError,match='expected one'):
        m.patch_main(tmp_path)

def test_link_gate_denies_missing_native_symbols(monkeypatch,tmp_path):
    import k6_native_inbox_link_gate as m
    monkeypatch.setattr(m,'verify',lambda elf,image:{
        'allowed':True,'flash_free':1016,'resident_bytes':976,
        'api27_callbacks':6})
    symbols='\n'.join(f'0800abcd 00000010 T {name}'
        for name in m.SYMBOLS if name!='k6_shared_probe_packet_failure')
    monkeypatch.setattr(m.subprocess,'check_output',lambda *a,**k:symbols)
    with pytest.raises(ValueError,match='packet_failure'):
        m.gate(tmp_path/'fake.elf',tmp_path/'fake.bin')
    symbols+='\n0800abcd 00000010 T k6_shared_probe_packet_failure'
    monkeypatch.setattr(m.subprocess,'check_output',lambda *a,**k:symbols)
    okay=m.gate(tmp_path/'fake.elf',tmp_path/'fake.bin')
    assert okay['native_inbox'] and not okay['hardware_qualified']
    monkeypatch.setattr(m,'verify',lambda elf,image:{
        'allowed':True,'flash_free':511,'resident_bytes':976,
        'api27_callbacks':6})
    with pytest.raises(ValueError,match='flash reserve'):
        m.gate(tmp_path/'fake.elf',tmp_path/'fake.bin')

C_PROBE=r"""
#include "k6_shared_resident_probe.c"
#include "k6_native_inbox_host.c"
int main(void) {
  k6sn_notice_t n;
  uint32_t seq;
  if(k6_shared_probe_init()!=0)return 1;
  if(k6_shared_probe_packet_failure()!=0 || k6_inbox_status()!=0)return 2;
  K6_SHARED_RESIDENT.packets.tx.generation=1;
  K6_SHARED_RESIDENT.packets.tx.state=K6MB_FAILED;
  if(k6_shared_probe_packet_failure()!=1)return 3;
  if(k6_inbox_status()!=(1|(1<<8)))return 4;
  if(k6_inbox_copy(0,&n)!=0 || n.kind!=K6SN_ERROR)return 5;
  if(n.length!=17)return 6;
  seq=n.sequence;
  if(k6_shared_probe_packet_failure()!=0 || K6_SHARED_RESIDENT.notifications.unread!=1)return 7;
  if(k6_inbox_local_action(seq,K6SN_ACT_ACK)!=0)return 8;
  if(k6_shared_probe_packet_failure()!=0 || K6_SHARED_RESIDENT.notifications.unread!=0)return 9;
  K6_SHARED_RESIDENT.packets.tx.generation=2;
  K6_SHARED_RESIDENT.packets.tx.state=K6MB_COMPLETE;
  K6_SHARED_RESIDENT.packets.tx.result=K6MB_TX_SENT;
  if(k6_shared_probe_packet_failure()!=0)return 10;
  K6_SHARED_RESIDENT.packets.tx.result=K6MB_TX_FAILED;
  if(k6_shared_probe_packet_failure()!=1)return 11;
  if(k6_inbox_status()!=(2|(1<<8)))return 12;
  if(k6_shared_probe_packet_failure()!=0)return 13;
  return 0;
}
"""

def test_trusted_host_packet_failure_bridge_is_deduplicated(tmp_path):
    if not shutil.which('cc'):
        pytest.skip('no C compiler')
    source=tmp_path/'packet.c';exe=tmp_path/'packet'
    source.write_text(C_PROBE)
    p=subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror',
        '-I',str(ROOT/'c/k6/mod'),str(source),'-o',str(exe)],
        capture_output=True,text=True,timeout=20)
    assert p.returncode==0,p.stderr
    result=subprocess.run([str(exe)],capture_output=True,timeout=10)
    assert result.returncode==0,result.returncode

def test_native_build_has_no_data_exposure_and_no_sotto_tail_edits():
    source=(ROOT/'c/k6/mod/k6_shared_resident_probe.c').read_text()
    assert 'k6ss_report_packet_result' in source
    assert 'observed_failed_generation' in source
    # The new host-only RX adapter can publish a fixed metadata notice,
    # but never accepts a free-form module message or SYSTEM/ERROR origin.
    assert 'k6sn_publish(' in source
    assert 'mode_id,K6SN_MODEM,K6SN_ACT_ACK,0,0' in source
    assert 'msg,8,generation,3600000u' in source
    assert '!mode_id || mode_id==0xffffu || !generation' in source
    assert 'serial_radio_mode=mode_id' in source
    for bad in ('tx_on(', 'tx_off(', 'fl_prog(', 'fl_erase(', 'serial_write(', 'api28', 'api29'):
        assert bad not in source
    core=(ROOT/'firmware/k6-aura/apply-native-inbox-build.py').read_text()
    assert 'k6_native_inbox_probe' in core
    assert 'K6_NATIVE_INBOX_RESIDENT_BEGIN' in core
