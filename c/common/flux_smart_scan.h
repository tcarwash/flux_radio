/* Caller-owned adaptive receive scheduler; no RF or persistence. MIT */
#ifndef FLUX_SMART_SCAN_H
#define FLUX_SMART_SCAN_H
#include <stdint.h>
#define FLUX_SMART_MAX 64u
enum {FLUX_SMART_UNKNOWN, FLUX_SMART_QUIET, FLUX_SMART_ACTIVE};
typedef struct {
    uint8_t activity, pinned;
} flux_smart_channel_t;
typedef struct {
    flux_smart_channel_t channel[FLUX_SMART_MAX];
    uint8_t count, coverage, turn, recent;
} flux_smart_scan_t;
/* Indices refer to an immutable caller-owned validated channel list. */
static inline int flux_smart_init(flux_smart_scan_t *s,unsigned n){
    if(!s||!n||n>FLUX_SMART_MAX)return 0;
    s->count=(uint8_t)n;s->coverage=s->turn=s->recent=0;
    for(unsigned i=0;i<n;i++){s->channel[i].activity=0;s->channel[i].pinned=0;}
    return 1;
}
static inline int flux_smart_observe(flux_smart_scan_t*s,unsigned i,unsigned state){
    if(!s||i>=s->count||s->count>FLUX_SMART_MAX||state>FLUX_SMART_ACTIVE)return 0;
    unsigned a=s->channel[i].activity;
    /* Unknown/aborted samples are NOT silence. */
    if(state==FLUX_SMART_ACTIVE)a+=((255u-a)>>2)+1u;
    else if(state==FLUX_SMART_QUIET)a-= (a+7u)>>3;
    s->channel[i].activity=(uint8_t)(a>255u?255u:a);
    return 1;
}
static inline int flux_smart_pin(flux_smart_scan_t*s,unsigned i,unsigned pin){
    if(!s||i>=s->count||s->count>FLUX_SMART_MAX||pin>1)return 0;
    s->channel[i].pinned=(uint8_t)pin;return 1;
}
/* At least every fourth selection is a round-robin coverage slot. Every
 * channel is therefore revisited within 4*N successful selection calls.
 * A caller must not advance on cancelled/unsettled probes. Tie-breaking
 * rotates; avoid immediate same-channel selection if an alternative exists.
 * Count refers to probes, not elapsed wall time or guaranteed burst capture. */
/* Optional bounded additive forecast; caller supplies one byte per channel.
 * NULL preserves the exact previous policy. Coverage slots ignore hints. */
static inline int flux_smart_next_biased(flux_smart_scan_t*s,const uint8_t *hint){

    if(!s||!s->count||s->count>FLUX_SMART_MAX)return -1;
    unsigned n=s->count,pick=s->coverage;
    if(!s->turn){
        if(++s->coverage==n)s->coverage=0;
    }else{
        unsigned best=0,idx=s->recent;
        for(unsigned j=0;j<n;j++){
            if(++idx==n)idx=0;
            if(idx==s->recent&&n>1)continue;
            unsigned score=s->channel[idx].activity+128u*s->channel[idx].pinned+(hint?hint[idx]:0u);
            if(!j||score>best){best=score;pick=idx;}
        }
    }
    s->turn=(s->turn+1u)&3u;s->recent=(uint8_t)pick;
    return (int)pick;
}
static inline int flux_smart_next(flux_smart_scan_t*s){return flux_smart_next_biased(s,0);}
#endif
