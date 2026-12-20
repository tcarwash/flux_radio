/* FPM1: optional exact-frequency RX priorities, distinct from discovery blocks.
 * Caller validates hardware receive support; data never grants tuning authority. MIT */
#ifndef FLUX_PRIORITY_MEMORIES_H
#define FLUX_PRIORITY_MEMORIES_H
#include "flux_smart_scan.h"
#include "flux_wire.h"
#define FLUX_PRIORITY_MAX 8u
#define FLUX_PRIORITY_BYTES 44u
typedef struct {uint32_t hz[FLUX_PRIORITY_MAX];uint8_t count;} flux_priority_memories_t;
typedef int (*flux_priority_rx_ok)(void*,uint32_t);
static inline int flux_priority_valid(const flux_priority_memories_t*p,flux_priority_rx_ok ok,void*ctx){
    if(!p||!ok||p->count>FLUX_PRIORITY_MAX)return 0;
    for(unsigned i=0;i<p->count;i++){
        if(!p->hz[i]||!ok(ctx,p->hz[i]))return 0;
        for(unsigned j=0;j<i;j++)if(p->hz[i]==p->hz[j])return 0;
    }
    return 1;
}
static inline int flux_priority_encode(uint8_t*b,unsigned n,const flux_priority_memories_t*p,
                                       flux_priority_rx_ok ok,void*ctx){
    if(!b||n!=FLUX_PRIORITY_BYTES||!flux_priority_valid(p,ok,ctx))return 0;
    b[0]='F';b[1]='P';b[2]='M';b[3]='1';b[4]=p->count;b[5]=b[6]=b[7]=0;
    for(unsigned i=0;i<FLUX_PRIORITY_MAX;i++)flux_put32(b+8+4*i,i<p->count?p->hz[i]:0);
    flux_put32(b+40,flux_crc32(b,40));return 1;
}
static inline int flux_priority_decode(flux_priority_memories_t*p,const uint8_t*b,unsigned n,
                                       flux_priority_rx_ok ok,void*ctx){
    if(!p||!b||n!=FLUX_PRIORITY_BYTES||b[0]!='F'||b[1]!='P'||b[2]!='M'||b[3]!='1'||
       b[5]||b[6]||b[7]||flux_get32(b+40)!=flux_crc32(b,40)||b[4]>FLUX_PRIORITY_MAX)return 0;
    flux_priority_memories_t t;t.count=b[4];
    for(unsigned i=0;i<FLUX_PRIORITY_MAX;i++){
        t.hz[i]=flux_get32(b+8+4*i);
        if(i>=t.count&&t.hz[i])return 0;
    }
    if(!flux_priority_valid(&t,ok,ctx))return 0;
    p->count=t.count;for(unsigned i=0;i<FLUX_PRIORITY_MAX;i++)p->hz[i]=t.hz[i];return 1;
}
enum {FLUX_PRIORITY_BLOCK=0,FLUX_PRIORITY_MEMORY=1};
typedef struct {uint32_t value;uint8_t kind;} flux_priority_choice_t;
/* Exactly one of the three adaptive slots per cycle can become a priority
 * memory. Mandatory coverage stays at 1/4 and adaptive blocks at 1/2.
 * With M priorities, each gets a visit within 4*M selections. Selection
 * counts are not elapsed time; caller owns settled observations, RF limits
 * and cancellation. Never feed a memory result into a discovery block. */
static inline int flux_priority_next(flux_smart_scan_t*s,const flux_priority_memories_t*p,
                                      uint8_t*cursor,flux_priority_choice_t*out){
    if(!s||!p||!cursor||!out||!s->count||s->count>FLUX_SMART_MAX||
       s->turn>3||p->count>FLUX_PRIORITY_MAX)return 0;
    if(p->count&&s->turn==2){
        if(*cursor>=p->count)*cursor=0;
        if(!p->hz[*cursor])return 0;
        out->kind=FLUX_PRIORITY_MEMORY;out->value=p->hz[*cursor];
        if(++*cursor>=p->count)*cursor=0;
        s->turn=3;return 1;
    }
    int k=flux_smart_next(s);
    if(k<0)return 0;
    out->kind=FLUX_PRIORITY_BLOCK;out->value=(unsigned)k;return 1;
}
#endif
