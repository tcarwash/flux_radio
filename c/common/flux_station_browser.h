/* Read-only recent-station browser, stable selection by identity tuple. MIT */
#ifndef FLUX_STATION_BROWSER_H
#define FLUX_STATION_BROWSER_H
#include "flux_network.h"
#include "flux_input.h"
typedef struct {
    uint32_t hz,heard_ms;
    uint16_t sightings,caps;
    uint8_t call[8],source;
} flux_station_row_t;
typedef struct {
    flux_station_row_t row[FLUX_PRESENCE_MAX];
    uint8_t count,selected;
} flux_station_browser_t;
enum {FLUX_STATION_NONE,FLUX_STATION_DETAILS,FLUX_STATION_EXIT};
static inline void flux_station_browser_init(flux_station_browser_t*b){
    if(b)b->count=b->selected=0;
}
static inline int flux_station_row_same(const flux_station_row_t*a,const flux_station_row_t*b){
    return a->hz==b->hz&&a->source==b->source&&flux_net_equal(a->call,b->call);
}
/* Only a matching locally observed FN1 frame can supply capabilities.
 * Multiple overlapping sessions are ambiguous: do not advertise actions. */
static inline unsigned flux_station_caps(const flux_net_state_t*n,const flux_presence_entry_t*e,uint32_t now){
    if(!n||e->source!=FLUX_PRESENCE_PACKET)return 0;
    unsigned matches=0,caps=0;
    for(unsigned i=0;i<FLUX_NET_PEERS;i++){
        const flux_net_peer_t*p=&n->peer[i];
        if(p->session&&now-p->heard_ms<FLUX_PRESENCE_TTL_MS&&p->hz==e->hz&&flux_net_equal(p->call,e->call)){
            matches++;if(p->heard_ms==e->heard_ms)caps=p->caps;
        }
    }
    return matches==1?caps:0;
}
/* Rebuild newest-first; preserve selection by full identity and provenance,
 * not row index. No borrowed pointers into volatile directory state. */
static inline int flux_station_browser_refresh(flux_station_browser_t*b,const flux_presence_t*p,
                                                const flux_net_state_t*n,uint32_t now){
    if(!b||!p||b->count>FLUX_PRESENCE_MAX)return 0;
    flux_station_row_t old;
    unsigned had=b->count&&b->selected<b->count;
    if(had)old=b->row[b->selected];
    b->count=b->selected=0;
    for(unsigned i=0;i<FLUX_PRESENCE_MAX;i++){
        const flux_presence_entry_t*e=&p->entry[i];
        if(!flux_presence_fresh(e,now)||!flux_presence_call_valid(e->call)||e->source<1||e->source>3)continue;
        unsigned j=b->count++;
        while(j&&now-b->row[j-1].heard_ms>now-e->heard_ms){b->row[j]=b->row[j-1];j--;}
        flux_station_row_t*r=&b->row[j];
        r->hz=e->hz;r->heard_ms=e->heard_ms;r->sightings=e->sightings;r->source=e->source;
        r->caps=(uint16_t)flux_station_caps(n,e,now);
        for(unsigned k=0;k<8;k++)r->call[k]=e->call[k];
    }
    if(had)for(unsigned i=0;i<b->count;i++)if(flux_station_row_same(&old,&b->row[i])){b->selected=(uint8_t)i;break;}
    return 1;
}
/* Menu only opens historical details. No tuning, call, TX or network
 * response. If rows expire, caller redraws before accepting another press. */
static inline unsigned flux_station_browser_key(flux_station_browser_t*b,flux_key_event_t e){
    if(!b||b->count>FLUX_PRESENCE_MAX)return FLUX_STATION_NONE;
    if(e.kind==FLUX_KEY_PRESS&&e.key==FLUX_KEY_EXIT)return FLUX_STATION_EXIT;
    if(!b->count||b->selected>=b->count)return FLUX_STATION_NONE;
    if(e.kind==FLUX_KEY_PRESS||e.kind==FLUX_KEY_REPEAT){
        if(e.key==FLUX_KEY_UP&&b->selected)b->selected--;
        else if(e.key==FLUX_KEY_DOWN&&b->selected+1u<b->count)b->selected++;
        else if(e.key==FLUX_KEY_MENU&&e.kind==FLUX_KEY_PRESS)return FLUX_STATION_DETAILS;
    }
    return FLUX_STATION_NONE;
}
#endif
