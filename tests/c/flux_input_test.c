/* SPDX-License-Identifier: MIT */
#include <assert.h>
#include "flux_input.h"
int main(void) {
    uint8_t raw = 0, held = 0;
    uint32_t repeat = 0;
    flux_key_event_t e;
#define S(k,t) flux_key_sample(&raw,&held,&repeat,k,t,400,150)
    assert(!flux_key_due(9,0) && flux_key_due(10,0));
    assert(flux_key_due(5,UINT32_MAX-4));
    assert(S('U',10).kind == FLUX_KEY_IDLE);
    assert(S(0,20).kind == FLUX_KEY_IDLE); /* bounce */
    assert(S('U',30).kind == FLUX_KEY_IDLE);
    e=S('U',40); assert(e.kind == FLUX_KEY_PRESS && e.key == 'U');
    assert(S('U',439).kind == FLUX_KEY_IDLE);
    e=S('U',440); assert(e.kind == FLUX_KEY_REPEAT && e.key == 'U');
    assert(S('U',589).kind == FLUX_KEY_IDLE);
    assert(S('U',590).kind == FLUX_KEY_REPEAT);
    assert(S(0,600).kind == FLUX_KEY_IDLE);
    e=S(0,610); assert(e.kind == FLUX_KEY_RELEASE && e.key == 'U');
    assert(S(0,620).kind == FLUX_KEY_IDLE);
    assert(S('M',630).kind == FLUX_KEY_IDLE);
    assert(S('M',640).kind == FLUX_KEY_PRESS);
    assert(S('M',2000).kind == FLUX_KEY_IDLE);
    assert(S('D',UINT32_MAX-20).kind == FLUX_KEY_IDLE);
    assert(S('D',UINT32_MAX-10).kind == FLUX_KEY_PRESS);
    assert(S('D',388).kind == FLUX_KEY_IDLE);
    assert(S('D',389).kind == FLUX_KEY_REPEAT);
    assert(S('D',900).kind == FLUX_KEY_REPEAT);
    assert(S('D',901).kind == FLUX_KEY_IDLE);
    return 0;
}
