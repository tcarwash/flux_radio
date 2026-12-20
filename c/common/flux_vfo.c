#include "flux_vfo.h"

static const uint32_t steps[3] = {5000u,10000u,25000u};

void flux_vfo_init(flux_vfo_t *v, uint32_t primary_hz, uint32_t secondary_hz) {
    if (!v) return;
    *v=(flux_vfo_t){{primary_hz, secondary_hz},0,0,0,0,{0}};
}
int flux_vfo_valid(uint32_t hz, const flux_vfo_range_t *ranges, unsigned n) {
    if (!hz || !ranges || !n || n > 16u) return 0;
    for (unsigned i=0;i<n;i++)
        if (ranges[i].lo <= ranges[i].hi &&
            hz >= ranges[i].lo && hz <= ranges[i].hi) return 1;
    return 0;
}
uint32_t flux_vfo_current(const flux_vfo_t *v) {
    return v ? v->hz[v->active & 1u] : 0;
}
uint32_t flux_vfo_step_hz(const flux_vfo_t *v) {
    return v ? steps[v->step_index % 3u] : 5000u;
}
int flux_vfo_adopt(flux_vfo_t *v, uint32_t hz,
                   const flux_vfo_range_t *ranges, unsigned count) {
    if (!v || !flux_vfo_valid(hz,ranges,count)) return 0;
    v->hz[v->active & 1u]=hz;
    v->edit_len=0;
    v->edit[0]=0;
    return 1;
}
static unsigned clear_edit(flux_vfo_t *v) {
    v->edit_len=0;v->edit[0]=0;
    return FLUX_VFO_REDRAW;
}
unsigned flux_vfo_key(flux_vfo_t *v, flux_key_event_t e,
                      const flux_vfo_range_t *ranges, unsigned count) {
    if (!v || (e.kind != FLUX_KEY_PRESS && e.kind != FLUX_KEY_REPEAT))
        return FLUX_VFO_NONE;
    uint8_t key=e.key;
    if (v->edit_len) {
        if (key==FLUX_KEY_EXIT) return clear_edit(v);
        if (key=='#') {
            if (v->edit_len>1) {
                v->edit[--v->edit_len]=0;
                return FLUX_VFO_REDRAW | FLUX_VFO_EDITING;
            }
            return clear_edit(v);
        }
        if (key==FLUX_KEY_MENU) {
            if (v->edit_len!=6u) return FLUX_VFO_REJECTED | FLUX_VFO_EDITING;
            uint32_t digits=0;
            for(unsigned i=0;i<6u;i++)
                digits=digits*10u+(uint32_t)(v->edit[i]-'0');
            uint32_t hz=digits*1000u;
            if (!flux_vfo_valid(hz,ranges,count))
                return FLUX_VFO_REJECTED | FLUX_VFO_EDITING;
            v->hz[v->active & 1u]=hz;
            return clear_edit(v)|FLUX_VFO_RETUNE;
        }
        if (key>='0' && key<='9' && v->edit_len<6u && e.kind==FLUX_KEY_PRESS) {
            v->edit[v->edit_len++]=(char)key;v->edit[v->edit_len]=0;
            return FLUX_VFO_REDRAW | FLUX_VFO_EDITING;
        }
        return FLUX_VFO_NONE;
    }
    if (e.kind==FLUX_KEY_REPEAT && key!=FLUX_KEY_UP && key!=FLUX_KEY_DOWN) return FLUX_VFO_NONE;
    if (e.kind==FLUX_KEY_PRESS && key>='0' && key<='9') {
        v->edit[0]=(char)key;v->edit[1]=0;v->edit_len=1;
        return FLUX_VFO_REDRAW | FLUX_VFO_EDITING;
    }
    if (key==FLUX_KEY_AB && e.kind==FLUX_KEY_PRESS) {
        v->active ^= 1u;
        return FLUX_VFO_REDRAW|FLUX_VFO_RETUNE;
    }
    if (key==FLUX_KEY_VM && e.kind==FLUX_KEY_PRESS) {
        v->tuning ^= 1u;
        return FLUX_VFO_REDRAW;
    }
    if (key=='*' && e.kind==FLUX_KEY_PRESS) {
        v->step_index=(uint8_t)((v->step_index+1u)%3u);
        return FLUX_VFO_REDRAW;
    }
    if (key==FLUX_KEY_UP || key==FLUX_KEY_DOWN) {
        uint32_t before=flux_vfo_current(v);
        uint32_t step=flux_vfo_step_hz(v);
        uint32_t after=before;
        if (key==FLUX_KEY_UP && before <= UINT32_MAX-step) after=before+step;
        else if (key==FLUX_KEY_DOWN && before>=step) after=before-step;
        if (!flux_vfo_valid(after,ranges,count) || after==before)
            return FLUX_VFO_REJECTED;
        v->hz[v->active & 1u]=after;
        return FLUX_VFO_REDRAW|FLUX_VFO_RETUNE;
    }
    if (key==FLUX_KEY_MENU && e.kind==FLUX_KEY_PRESS)
        return FLUX_VFO_MENU;
    return FLUX_VFO_NONE;
}
