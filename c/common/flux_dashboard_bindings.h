/* FDB1 data-only dashboard layout; caller owns sampled state. MIT */
#ifndef FLUX_DASHBOARD_BINDINGS_H
#define FLUX_DASHBOARD_BINDINGS_H
#include "flux_display.h"
#include "flux_station_browser.h"
#include "flux_smart_scan.h"
#define FLUX_BIND_MAX 6u
#define FLUX_BIND_BYTES 16u
enum {FLUX_BIND_HEARD=1,FLUX_BIND_STATIONS,FLUX_BIND_SCAN,FLUX_BIND_INBOX,FLUX_BIND_VFO,FLUX_BIND_RSSI,FLUX_BIND_BATTERY,FLUX_BIND_COUNT};
typedef struct {uint8_t n,id[FLUX_BIND_MAX];} flux_binding_layout_t;
/* Ordered rows, responsive to geometry, no scripts/actions/native pointers. */
static inline int flux_binding_valid(const flux_binding_layout_t*l){
    if(!l||!l->n||l->n>FLUX_BIND_MAX)return 0;
    unsigned used=0;
    for(unsigned i=0;i<l->n;i++){
        unsigned id=l->id[i];
        if(!id||id>=FLUX_BIND_COUNT||(used&(1u<<id)))return 0;
        used|=1u<<id;
    }
    return 1;
}
static inline int flux_binding_encode(uint8_t*b,unsigned n,const flux_binding_layout_t*l){
    if(!b||n!=FLUX_BIND_BYTES||!flux_binding_valid(l))return 0;
    b[0]='F';b[1]='D';b[2]='B';b[3]='1';b[4]=l->n;b[5]=0;
    for(unsigned i=0;i<FLUX_BIND_MAX;i++)b[6+i]=i<l->n?l->id[i]:0;
    flux_put32(b+12,flux_crc32(b,12));return 1;
}
static inline int flux_binding_decode(flux_binding_layout_t*l,const uint8_t*b,unsigned n){
    if(!l||!b||n!=FLUX_BIND_BYTES||b[0]!='F'||b[1]!='D'||b[2]!='B'||b[3]!='1'||
       b[5]||flux_get32(b+12)!=flux_crc32(b,12))return 0;
    flux_binding_layout_t t;t.n=b[4];
    for(unsigned i=0;i<FLUX_BIND_MAX;i++){t.id[i]=b[6+i];if(i>=t.n&&t.id[i])return 0;}
    if(!flux_binding_valid(&t))return 0;
    l->n=t.n;for(unsigned i=0;i<FLUX_BIND_MAX;i++)l->id[i]=t.id[i];return 1;
}
/* Validity bits distinguish unavailable providers from measured zero.
 * No synthetic values; caller supplies coherent read-only snapshot. */
enum {FLUX_BIND_HAVE_STATIONS=1,FLUX_BIND_HAVE_SCAN=2,FLUX_BIND_HAVE_INBOX=4,FLUX_BIND_HAVE_VFO=8,FLUX_BIND_HAVE_RSSI=16,FLUX_BIND_HAVE_BATTERY=32};
typedef struct {
    const flux_presence_t*stations;
    const flux_smart_scan_t*scan;
    uint32_t now,hz;
    int16_t rssi_dbm;
    uint8_t valid,unread,battery_bars;
} flux_binding_data_t;
int flux_binding_draw(const flux_display_caps_t*,const flux_display_ops_t*,
                      const flux_binding_layout_t*,const flux_binding_data_t*);
int flux_station_browser_draw(const flux_display_caps_t*,const flux_display_ops_t*,
                              const flux_station_browser_t*,uint32_t now);
#endif
