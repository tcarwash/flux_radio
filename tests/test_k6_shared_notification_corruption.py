"""Reject malformed shared inbox counters without reading beyond its slots."""
from pathlib import Path
import shutil
import subprocess
import pytest

ROOT=Path(__file__).resolve().parents[1]
SRC=r"""
#include <stdint.h>
#include <string.h>
#include "k6_shared_services.h"
struct guarded {
  uint64_t left;
  k6sn_box_t box;
  uint64_t right;
};
int main(void) {
  struct guarded g;
  k6sn_notice_t out;
  uint8_t intent=99;
  uint32_t seq=777;
  unsigned i;
  static const uint8_t msg[]="A";
  memset(&g,0,sizeof(g));
  g.left=UINT64_C(0x1234567887654321);
  g.right=UINT64_C(0x8765432112345678);
  k6sn_init(&g.box);
  memset(&out,0x5a,sizeof(out));
  /* Empty, index==count and a very large index are never valid. */
  if(k6sn_get(&g.box,0,&out)!=K6SN_E_NOT_FOUND) return 1;
  if(k6sn_get(&g.box,UINT32_MAX,&out)!=K6SN_E_NOT_FOUND) return 2;
  k6sn_erase(&g.box,0);
  if(g.box.count || g.box.unread) return 3;

  if(k6sn_publish(&g.box,0,0,K6SN_SYSTEM,K6SN_ACT_ACK,1,
                  0,msg,1,1,60,&seq)!=K6SN_OK) return 4;
  if(g.box.count!=1 || g.box.unread!=1) return 5;
  if(k6sn_get(&g.box,1,&out)!=K6SN_E_NOT_FOUND) return 6;
  k6sn_erase(&g.box,1); /* must not erase the first message */
  if(g.box.count!=1 || g.box.unread!=1) return 7;

  /* Poison only the counter as a prospective corrupt restored snapshot.
   * The system must reject, not scan or use queue[count].
   */
  g.box.count=255;
  if(k6sn_get(&g.box,0,&out)!=K6SN_E_NOT_FOUND) return 8;
  for(i=0;i<sizeof(out);i++) if(((uint8_t*)&out)[i]!=0x5a) return 9;
  if(k6sn_publish(&g.box,0,0,K6SN_SYSTEM,K6SN_ACT_ACK,1,
                  0,msg,1,3,60,&seq)!=K6SN_E_INVALID) return 10;
  if(seq!=1 || g.box.count!=255) return 11;
  if(k6sn_user_action(&g.box,1,K6SN_ACT_ACK,1,&intent)!=K6SN_E_INVALID) return 12;
  if(intent!=99) return 13;
  k6sn_erase(&g.box,0);
  k6sn_expire(&g.box,UINT32_MAX);
  if(g.box.count!=255) return 14;
  if(k6sn_led_policy(&g.box,0,0,0)!=K6SN_LED_ERROR) return 15;
  if(k6sn_led_policy(&g.box,1,0,0)!=K6SN_LED_TX) return 16;
  if(k6sn_led_policy(&g.box,0,1,0)!=K6SN_LED_BATTERY) return 17;
  if(g.left!=UINT64_C(0x1234567887654321) ||
     g.right!=UINT64_C(0x8765432112345678)) return 18;

  /* Reset returns normal semantics and a count==depth box is valid.
   * Source quotas still protect the reserved host slot.
   */
  k6sn_init(&g.box);
  for(i=0;i<4;i++) {
    if(k6sn_publish(&g.box,0,0,K6SN_SYSTEM,K6SN_ACT_ACK,1,
                    0,msg,1,i+1,600,&seq)!=K6SN_OK) return 19;
  }
  if(g.box.count!=4 || g.box.unread!=4) return 20;
  if(k6sn_get(&g.box,4,&out)!=K6SN_E_NOT_FOUND) return 21;
  k6sn_erase(&g.box,4);
  if(g.box.count!=4 || g.box.unread!=4) return 22;
  if(g.left!=UINT64_C(0x1234567887654321) ||
     g.right!=UINT64_C(0x8765432112345678)) return 23;
  return 0;
}
"""

@pytest.mark.parametrize("sanitizers",[False,True])
def test_malformed_restored_count_fails_closed(tmp_path,sanitizers):
    cc=shutil.which("cc")
    if not cc: pytest.skip("C compiler unavailable")
    src=tmp_path/"guard.c"
    exe=tmp_path/"guard"
    src.write_text(SRC)
    cmd=[cc,"-std=c11","-O1","-g","-Wall","-Wextra","-Werror"]
    if sanitizers:
        cmd+=["-fsanitize=address,undefined","-fno-omit-frame-pointer"]
    cmd+=["-I",str(ROOT/"c/k6/mod"),str(src),"-o",str(exe)]
    proc=subprocess.run(cmd,capture_output=True,text=True,timeout=35)
    if proc.returncode:
        if sanitizers and ("unrecognized" in proc.stderr or "unsupported" in proc.stderr):
            pytest.skip("C compiler sanitizer unavailable")
        raise AssertionError(proc.stderr)
    result=subprocess.run([str(exe)],capture_output=True,text=True,timeout=20)
    assert result.returncode==0, f"{result.returncode}: {result.stderr}"
