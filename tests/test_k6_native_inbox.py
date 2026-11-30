"""Native inbox C ownership/auth invariant tests (no radio hardware)."""
from pathlib import Path
import subprocess
import shutil
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from k6_native_inbox_probe import apply

SOURCE=r"""
#include "k6_shared_services.h"
k6ss_bus_t K6_SHARED_RESIDENT;
#include "k6_native_inbox_host.c"
int main(void) {
  uint32_t seq=0;
  static const uint8_t call[8]={'K','7','A','B','C',0,0,0};
  k6sn_notice_t n;
  if(k6ss_init(&K6_SHARED_RESIDENT,0,0))return 1;
  if(k6_inbox_status()!=0)return 2;
  if(k6_inbox_copy(0,&n)==0)return 3;
  if(k6_inbox_local_action(1,K6SN_ACT_ACK)==0)return 4;
  if(k6sn_publish(&K6_SHARED_RESIDENT.notifications,100,4,K6SN_INBOX,
       K6SN_ACT_OPEN,0,call,(const uint8_t*)"TEST PRIVATE MSG",16,
       11,0,&seq)!=0)return 5;
  if(k6_inbox_status()!=(1|1<<8))return 6;
  if(k6_inbox_copy(0,&n)!=0||n.sequence!=seq||n.length!=16)return 7;
  if(k6_inbox_local_action(seq,K6SN_ACT_OPEN)==0)return 8;
  if(k6_inbox_status()!=(1|1<<8))return 9;
  if(k6_inbox_local_action(seq+1,K6SN_ACT_ACK)==0)return 10;
  if(k6_inbox_local_action(seq,K6SN_ACT_ACK)!=0)return 11;
  if(k6_inbox_status()!=1)return 12;
  if(k6_inbox_local_action(seq,K6SN_ACT_DISMISS)!=0)return 13;
  if(k6_inbox_status()!=0 || k6_inbox_copy(0,&n)==0)return 14;
  /* A directed notice may legitimately omit a callsign. */
  if(k6sn_publish(&K6_SHARED_RESIDENT.notifications,100,5,K6SN_INBOX,
       K6SN_ACT_ACK,0,0,(const uint8_t*)"NO CALL",7,
       13,0,&seq)!=0)return 19;
  if(k6_inbox_copy(0,&n)!=0 || n.callsign[0]!=0)return 20;
  if(k6_inbox_local_action(seq,K6SN_ACT_DISMISS)!=0)return 21;
  /* Fail-closed and no disclosure of malformed resident text. */
  if(k6sn_publish(&K6_SHARED_RESIDENT.notifications,100,4,K6SN_MODEM,
       K6SN_ACT_ACK,0,0,(const uint8_t*)"MODEM READY",11,
       12,0,&seq)!=0)return 15;
  K6_SHARED_RESIDENT.notifications.queue[0].length=25;
  if(k6_inbox_copy(0,&n)==0)return 16;
  K6_SHARED_RESIDENT.notifications.queue[0].length=11;
  K6_SHARED_RESIDENT.notifications.queue[0].text[2]=0;
  if(k6_inbox_copy(0,&n)==0)return 17;
  K6_SHARED_RESIDENT.notifications.count=255;
  if(k6_inbox_status()>=0 || k6_inbox_copy(0,&n)==0)return 18;
  return 0;
}
"""

def test_no_default_or_physical_overlay():
    with pytest.raises(ValueError,match='isolated'):
        apply(ROOT/'firmware/k6-aura/build/aura-fd6818b-port')
    script=(ROOT/'tools/k6_native_inbox_probe.py').read_text()
    assert 'k6_shared_resident_probe.o' in script
    assert 'K6_SHARED_VFO_BADGE_BEGIN' in script
    assert 'k6_native_inbox' in script
    assert 'c/k6/k6_mod.h' not in script
    assert 'api->fl_read' not in script

def test_c_boundaries_denied_before_local_gesture(tmp_path):
    if not shutil.which('cc'):pytest.skip('C compiler unavailable')
    src=tmp_path/'native.c';exe=tmp_path/'native'
    src.write_text(SOURCE)
    cp=subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror',
       '-I',str(ROOT/'c/k6/mod'),str(src),'-o',str(exe)],
       capture_output=True,text=True,timeout=25)
    assert cp.returncode==0,cp.stderr
    run=subprocess.run([str(exe)],capture_output=True,text=True,timeout=15)
    assert run.returncode==0,(run.returncode,run.stdout,run.stderr)

def test_private_host_accessor_no_module_or_rf_calls():
    c=(ROOT/'c/k6/mod/k6_native_inbox_host.c').read_text()
    for bad in ('tx_on(', 'tx_off(', 'fl_read(', 'fl_write(', 'spi_', 'gpio',
                'printf(', 'puts(', 'km_cable_', 'serial_'):
        assert bad not in c
    assert 'requested!=K6SN_ACT_ACK' in c
    assert 'requested!=K6SN_ACT_DISMISS' in c
    # The native-only ACK/dismiss specialization must retain the same
    # queue erase and unread-accounting primitives as generic user_action.
    assert 'k6sn_erase(b,i)' in c
    assert 'n->unread=0;b->unread--;' in c
    assert 'b->count>K6SN_DEPTH' in c
    assert 'k6sn_get' in c
    assert '_Static_assert(sizeof(k6sn_notice_t) == 56' in c
