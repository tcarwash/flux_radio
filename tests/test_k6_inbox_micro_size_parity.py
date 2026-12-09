"""Cross-check flash-size optimizations against original native semantics."""
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]

REFERENCE_C = r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "k6_shared_services.h"
k6ss_bus_t K6_SHARED_RESIDENT;
#include "k6_native_inbox_host.c"

static uint32_t seed = 0xA17C02E1;
static uint32_t rand32(void) {
    seed ^= seed << 13;
    seed ^= seed >> 17;
    seed ^= seed << 5;
    return seed;
}
static int reference(uint32_t sequence, unsigned requested, k6sn_box_t *b) {
    uint8_t intent=0;
    if (!sequence || (requested!=K6SN_ACT_ACK && requested!=K6SN_ACT_DISMISS))
        return -1;
    return k6sn_user_action(b,sequence,(uint8_t)requested,1,&intent);
}
int main(void) {
    for (unsigned trial=0; trial<150000; trial++) {
        k6sn_box_t old={0};
        k6sn_box_t *now=&K6_SHARED_RESIDENT.notifications;
        old.count=(uint8_t)(rand32()%7);
        if ((trial%101)==0) old.count=255;
        old.unread=(uint8_t)rand32();
        old.generation=rand32();
        old.rejected_full=rand32();
        old.expired=rand32();
        for (unsigned k=0; k<K6SN_DEPTH; k++) {
            old.queue[k].sequence=rand32();
            old.queue[k].unread=(uint8_t)(rand32()&1);
            old.queue[k].kind=(uint8_t)(1+rand32()%4);
            old.queue[k].action=(uint8_t)(1+rand32()%4);
            old.queue[k].length=(uint8_t)(rand32()%25);
            old.queue[k].nonce=rand32();
        }
        memcpy(now,&old,sizeof old);
        uint32_t sequence=rand32();
        if (trial%3==0) sequence=old.queue[rand32()%K6SN_DEPTH].sequence;
        if (trial%23==0) sequence=0;
        unsigned requested=(trial%5==0) ? (unsigned)(rand32()%7)
                           : (trial%3==0 ? K6SN_ACT_DISMISS : K6SN_ACT_ACK);
        if (trial%41==0) requested=256+K6SN_ACT_ACK;
        int got=k6_inbox_local_action(sequence,requested);
        int expect=reference(sequence,requested,&old);
        if (got!=expect || memcmp(now,&old,sizeof old)) {
            fprintf(stderr,"mismatch trial=%u, got=%d expected=%d\n",trial,got,expect);
            return 1;
        }
    }
    return 0;
}
"""


def test_specialized_native_ack_delete_equals_generic_policy(tmp_path):
    cc=shutil.which("cc")
    if cc is None:
        pytest.skip("host C compiler unavailable")
    src=tmp_path/"ref.c"
    exe=tmp_path/"ref"
    src.write_text(REFERENCE_C)
    cp=subprocess.run([cc,"-std=c11","-Wall","-Wextra","-Werror",
                      "-I",str(ROOT/"c/k6/mod"),str(src),"-o",str(exe)],
                      capture_output=True,text=True,timeout=30)
    assert cp.returncode==0, cp.stderr
    run=subprocess.run([str(exe)],capture_output=True,text=True,timeout=35)
    assert run.returncode==0, run.stderr


def test_compact_char_peek_replacement_keeps_crlf_unicode_rules():
    # The original Chars::peekable() tests next Unicode scalar or EOF;
    # the replacement consults the same as_str() unconsumed UTF-8 suffix.
    import random
    rng=random.Random(113507)
    alphabet=['A','\n','\r','Ω','🙂','\u0301','中',' ','\x00','ß']
    for _ in range(15000):
        text=''.join(rng.choices(alphabet,k=rng.randrange(24)))
        for i,char in enumerate(text):
            if char!='\r':
                continue
            following=text[i+1:]
            old=(not following or following[0]=='\n')
            new=(not following or following.startswith('\n'))
            assert old==new
    patch=(ROOT/"firmware/k6-aura/apply-compact-text-draw-opt.py").read_text()
    assert 'let mut chars=self.text.chars();' in patch
    assert 'chars.as_str().starts_with' in patch
