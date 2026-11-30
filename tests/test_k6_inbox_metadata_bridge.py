"""Native Inbox preserves trusted/system versus provider-reported RX metadata."""
from pathlib import Path
import shutil
import subprocess
import pytest

ROOT=Path(__file__).resolve().parents[1]
INC=ROOT/"c/k6/mod"
SOURCE=r'''
#include <stdint.h>
#include <string.h>
#include "k6_shared_host_events.h"
k6ss_bus_t K6_SHARED_RESIDENT;
#include "k6_native_inbox_host.c"

int main(void){
  static const uint8_t call[8]={'K','7','A','B','C',0,0,0};
  static const uint8_t payload[3]={0,1,2};
  static const uint8_t text[]="CQ TEST 73";
  k6sn_notice_t notice;
  uint32_t generation=0,sequence=0;
  int notice_rc=-123,rx;
  if(k6ss_init(&K6_SHARED_RESIDENT,0,0)!=0)return 1;
  rx=k6ss_host_rx(&K6_SHARED_RESIDENT,200,1,payload,sizeof(payload),
                 call,text,sizeof(text)-1,&generation,&notice_rc);
  if(rx!=K6MB_OK || notice_rc!=K6SN_OK || generation==0)return 2;
  if(k6_inbox_status()!=(1|1<<8))return 3;
  if(k6_inbox_copy(0,&notice)!=0 || notice.kind!=K6SN_INBOX ||
     notice.source!=1 || notice.unread!=1 || notice.length!=10 ||
     memcmp(notice.callsign,call,8)!=0 || memcmp(notice.text,text,10)!=0)return 4;
  // Host-only reason is independently trusted and has no caller/mode.
  if(k6ss_publish_host_event(&K6_SHARED_RESIDENT,220,K6HE_LOW_BATTERY,
                             1,&sequence)!=K6SN_OK || sequence==0)return 5;
  if(k6_inbox_copy(1,&notice)!=0 || notice.kind!=K6SN_ERROR ||
     notice.source!=0 || notice.callsign[0]!=0)return 6;
  // No-preview packets are still accepted into RX, but must not create a
  // misleading message row with an invented sender or display text.
  rx=k6ss_host_rx(&K6_SHARED_RESIDENT,250,0x1234,payload,sizeof(payload),
                  0,0,0,&generation,&notice_rc);
  if(rx!=K6MB_OK || notice_rc==K6SN_OK || k6_inbox_status()!=(2|2<<8))return 7;
  if(k6_inbox_local_action(sequence,2)==0 || k6_inbox_status()!=(2|2<<8))return 8;
  return 0;
}
'''

def test_c_rx_bridge_preserves_sender_mode_and_system_provenance(tmp_path):
    if shutil.which("cc") is None:
        pytest.skip("host C compiler unavailable")
    src=tmp_path/"rx.c"; exe=tmp_path/"rx"
    src.write_text(SOURCE)
    done=subprocess.run(["cc","-std=c99","-O2","-Wall","-Wextra",
                         "-Werror","-I",str(INC),str(src),"-o",str(exe)],
                        capture_output=True,text=True,timeout=30)
    assert done.returncode==0,done.stderr
    out=subprocess.run([str(exe)],capture_output=True,text=True,timeout=10)
    assert out.returncode==0,(out.returncode,out.stdout,out.stderr)
