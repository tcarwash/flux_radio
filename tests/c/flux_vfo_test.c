#include <assert.h>
#include <stdint.h>
#include "flux_vfo.h"
static flux_vfo_range_t bands[]={{108000000u,174000000u},
                                 {220000000u,260000000u},
                                 {400000000u,520000000u}};
static unsigned press(flux_vfo_t *v, int k) {
    return flux_vfo_key(v,(flux_key_event_t){FLUX_KEY_PRESS,(uint8_t)k},bands,3);
}
int main(void) {
    flux_vfo_t v;
    flux_vfo_init(&v,439500000u,146520000u);
    assert(flux_vfo_current(&v)==439500000u);
    assert(flux_vfo_step_hz(&v)==5000u);
    assert(press(&v,'W')&FLUX_VFO_RETUNE);
    assert(v.active==1 && flux_vfo_current(&v)==146520000u);
    assert(press(&v,'V')&FLUX_VFO_REDRAW);
    assert(v.tuning);
    assert(press(&v,'U')&FLUX_VFO_RETUNE);
    assert(flux_vfo_current(&v)==146525000u);
    assert(press(&v,'*')&FLUX_VFO_REDRAW);
    assert(flux_vfo_step_hz(&v)==10000u);
    assert(flux_vfo_key(&v,(flux_key_event_t){FLUX_KEY_REPEAT,'D'},bands,3)&FLUX_VFO_RETUNE);
    assert(flux_vfo_current(&v)==146515000u);
    assert(press(&v,'V')&FLUX_VFO_REDRAW);
    assert(!(press(&v,'U')&FLUX_VFO_RETUNE));
    assert(press(&v,'1')&FLUX_VFO_EDITING);
    for (const char *p="62550"; *p; ++p) assert(press(&v,*p)&FLUX_VFO_EDITING);
    assert(v.edit_len==6 && flux_vfo_current(&v)==146515000u);
    assert(press(&v,'M')&FLUX_VFO_RETUNE);
    assert(!v.edit_len && flux_vfo_current(&v)==162550000u);
    assert(press(&v,'7')&FLUX_VFO_EDITING);
    for (const char *p="99999"; *p; ++p) press(&v,*p);
    assert(press(&v,'M')&FLUX_VFO_REJECTED);
    assert(v.edit_len==6 && flux_vfo_current(&v)==162550000u);
    assert(press(&v,'#')&FLUX_VFO_EDITING);
    assert(v.edit_len==5);
    assert(press(&v,'X')&FLUX_VFO_REDRAW);
    assert(!v.edit_len);
    assert(press(&v,'1')&FLUX_VFO_EDITING);
    assert(press(&v,'M')&FLUX_VFO_REJECTED);
    assert(press(&v,'X')&FLUX_VFO_REDRAW);
    assert(press(&v,'M')==FLUX_VFO_MENU);
    assert(!flux_vfo_adopt(&v,350000000u,bands,3));
    assert(flux_vfo_current(&v)==162550000u);
    assert(flux_vfo_adopt(&v,145500000u,bands,3));
    assert(flux_vfo_current(&v)==145500000u);
    assert(!flux_vfo_valid(0,bands,3));
    assert(!flux_vfo_valid(UINT32_MAX,bands,3));
    assert(!flux_vfo_valid(100000000,bands,3));
    assert(!flux_vfo_valid(145000000,0,0));
    flux_vfo_init(&v,520000000u,146520000u);
    press(&v,'V');
    assert(press(&v,'U')&FLUX_VFO_REJECTED);
    assert(flux_vfo_current(&v)==520000000u);
    flux_vfo_init(&v,108000000u,146520000u);
    press(&v,'V');
    assert(press(&v,'D')&FLUX_VFO_REJECTED);
    assert(flux_vfo_current(&v)==108000000u);
    assert(flux_vfo_key(&v,(flux_key_event_t){FLUX_KEY_RELEASE,'1'},bands,3)==0);
    return 0;
}
