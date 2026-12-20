/* FSL1: portable data-only Smart Scan checkpoint. MIT */
#ifndef FLUX_SCAN_HISTORY_H
#define FLUX_SCAN_HISTORY_H
#include "flux_smart_scan.h"
#include "flux_wire.h"
#define FLUX_HISTORY_MAX_BYTES (12u+12u*FLUX_SMART_MAX)
typedef struct {uint32_t first,step;uint16_t count;} flux_scan_key_t;
static inline unsigned flux_history_bytes(unsigned n){return n&&n<=FLUX_SMART_MAX?12u+12u*n:0;}
static inline int flux_history_key_ok(const flux_scan_key_t*k){
    if(!k||!k->first||!k->count||k->count>4096u)return 0;
    if(k->count==1)return !k->step;
    /* Avoid wrap without requiring MCU division helpers. */
    if(!k->step||k->step>1048575u)return 0;
    return (uint32_t)(k->count-1u)*k->step<=UINT32_MAX-k->first;
}
static inline int flux_history_keys_ok(const flux_scan_key_t*k,unsigned n){
    if(!k||!flux_history_bytes(n))return 0;
    for(unsigned i=0;i<n;i++){
        if(!flux_history_key_ok(k+i))return 0;
        for(unsigned j=0;j<i;j++)
            if(k[i].first==k[j].first&&k[i].step==k[j].step&&k[i].count==k[j].count)return 0;
    }
    return 1;
}
/* Caller supplies current target-validated keys. A record never authorizes tuning.
 * No scheduler cursors or clock values persisted. Atomic decode: no mutation on
 * malformed CRC, length, invalid pins or different/reordered scan plan. */
static inline int flux_history_encode(uint8_t*b,unsigned bytes,const flux_smart_scan_t*s,const flux_scan_key_t*k){
    if(!s||!b||bytes!=flux_history_bytes(s->count)||!flux_history_keys_ok(k,s->count))return 0;
    for(unsigned i=0;i<s->count;i++)if(s->channel[i].pinned>1)return 0;
    b[0]='F';b[1]='S';b[2]='L';b[3]='1';b[4]=s->count;b[5]=b[6]=b[7]=0;
    for(unsigned i=0;i<s->count;i++){
        uint8_t*p=b+8+12*i;
        flux_put32(p,k[i].first);flux_put32(p+4,k[i].step);flux_put16(p+8,k[i].count);
        p[10]=s->channel[i].activity;p[11]=s->channel[i].pinned;
    }
    flux_put32(b+bytes-4,flux_crc32(b,bytes-4));return 1;
}
static inline int flux_history_decode(flux_smart_scan_t*s,const flux_scan_key_t*k,unsigned n,const uint8_t*b,unsigned bytes){
    if(!s||!b||!flux_history_keys_ok(k,n)||bytes!=flux_history_bytes(n)||
       b[0]!='F'||b[1]!='S'||b[2]!='L'||b[3]!='1'||b[4]!=n||b[5]||b[6]||b[7]||
       flux_get32(b+bytes-4)!=flux_crc32(b,bytes-4))return 0;
    for(unsigned i=0;i<n;i++){
        const uint8_t*p=b+8+12*i;
        if(flux_get32(p)!=k[i].first||flux_get32(p+4)!=k[i].step||flux_get16(p+8)!=k[i].count||p[11]>1)return 0;
    }
    flux_smart_init(s,n);
    for(unsigned i=0;i<n;i++){
        const uint8_t*p=b+8+12*i;
        s->channel[i].activity=p[10];s->channel[i].pinned=p[11];
    }
    return 1;
}
#endif
