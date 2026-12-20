/* Shared Flux standby presentation model: dual VFO identity and RX state.
 * Mirrors K6 standby semantics while leaving pixels/keys/RF board-owned.
 * No driver, display, allocator, storage or TX dependency. MIT. */
#ifndef FLUX_STANDBY_VIEW_H
#define FLUX_STANDBY_VIEW_H
#include <stdint.h>
#include "flux_vfo.h"

typedef struct {
    char line[2][11]; /* 'A>439.500', 'B 146.520', NUL */
    uint8_t active;
    uint8_t tuning;
    uint8_t editing;
} flux_standby_view_t;

/* The K6 presents both VFO frequencies and active-side identity. The
 * UV-21 currently tunes in kHz increments, so show the full MHz.kHz
 * resolution without inventing additional measured precision. */
static inline void flux_standby_frequency(char dst[11],uint32_t hz,
                                           unsigned side,unsigned active){
    uint32_t mhz=hz/1000000u;
    uint32_t khz=(hz/1000u)%1000u;
    dst[0]=side?'B':'A';
    dst[1]=side==active?'>':' ';
    dst[2]=(char)('0'+mhz/100u%10u);
    dst[3]=(char)('0'+mhz/10u%10u);
    dst[4]=(char)('0'+mhz%10u);
    dst[5]='.';
    dst[6]=(char)('0'+khz/100u);
    dst[7]=(char)('0'+khz/10u%10u);
    dst[8]=(char)('0'+khz%10u);
    dst[9]=0;
}

static inline void flux_standby_view(const flux_vfo_t *v,flux_standby_view_t *out){
    if(!out)return;
    out->active=out->tuning=out->editing=0;
    if(!v){out->line[0][0]=out->line[1][0]=0;return;}
    out->active=(uint8_t)(v->active&1u);
    out->tuning=(uint8_t)(!!v->tuning);
    out->editing=(uint8_t)(v->edit_len>0u&&v->edit_len<=6u);
    for(unsigned i=0;i<2u;i++)flux_standby_frequency(out->line[i],v->hz[i],i,out->active);
    if(out->editing){
        /* Preserve the K6 habit of showing a *pending* VFO edit, while
         * retaining the inactive VFO's actual current frequency. */
        char *s=out->line[out->active];
        for(unsigned j=0;j<6u;j++){
            unsigned at=j<3u?2u+j:3u+j;
            char digit=j<v->edit_len?v->edit[j]:'_';
            s[at]=(digit>='0'&&digit<='9')?digit:'_';
        }
    }
}
#endif
