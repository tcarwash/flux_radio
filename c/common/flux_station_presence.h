/* Local heard-station directory; claims are not authenticated identities. MIT */
#ifndef FLUX_STATION_PRESENCE_H
#define FLUX_STATION_PRESENCE_H
#include <stdint.h>
#define FLUX_PRESENCE_MAX 16u
#define FLUX_PRESENCE_TTL_MS 1800000u
enum {FLUX_PRESENCE_FLUX_ID=1, FLUX_PRESENCE_PACKET=2, FLUX_PRESENCE_REPEATER_ID=3};
enum {FLUX_PRESENCE_INVALID=-1, FLUX_PRESENCE_REPEAT=0, FLUX_PRESENCE_NEW=1};
typedef struct {
    uint32_t hz, heard_ms;
    uint16_t sightings;
    uint8_t source, call[8];
} flux_presence_entry_t;
typedef struct {
    flux_presence_entry_t entry[FLUX_PRESENCE_MAX];
    uint32_t generation;
} flux_presence_t;
static inline int flux_presence_call_valid(const uint8_t*c){
    if(!c)return 0;
    unsigned letters=0,digits=0,end=0;
    for(unsigned i=0;i<8;i++){
        unsigned ch=c[i];
        if(!ch){end=1;continue;}
        if(end)return 0;
        if(ch>='A'&&ch<='Z')letters++;
        else if(ch>='0'&&ch<='9')digits++;
        else return 0;
    }
    return letters&&digits&&letters+digits>=3;
}
static inline void flux_presence_init(flux_presence_t*p){
    if(!p)return;
    p->generation=0;
    for(unsigned i=0;i<FLUX_PRESENCE_MAX;i++)p->entry[i].hz=0;
}
static inline int flux_presence_fresh(const flux_presence_entry_t*e,uint32_t now){
    return e&&e->hz&&now-e->heard_ms<FLUX_PRESENCE_TTL_MS;
}
/* Maintenance must run at least once per TTL on a monotonic clock.
 * Clear expired slots so they cannot reappear after a full timer wrap. */
static inline void flux_presence_expire(flux_presence_t*p,uint32_t now){
    if(p)for(unsigned i=0;i<FLUX_PRESENCE_MAX;i++)
        if(p->entry[i].hz&&!flux_presence_fresh(&p->entry[i],now))p->entry[i].hz=0;
}
/* Caller must have validated/decoded a station identifier before admission.
 * The directory never parses commands, relays packets or keys a transmitter.
 * Distinct sources and frequencies cannot silently merge identities. */
static inline int flux_presence_heard(flux_presence_t*p,const uint8_t call[8],
    uint32_t hz,uint32_t now,unsigned source){
    if(!p||!hz||source<1||source>3||!flux_presence_call_valid(call))return FLUX_PRESENCE_INVALID;
    flux_presence_expire(p,now);
    unsigned slot=FLUX_PRESENCE_MAX,oldest=0;uint32_t age=0;
    for(unsigned i=0;i<FLUX_PRESENCE_MAX;i++){
        flux_presence_entry_t *e=&p->entry[i];
        if(!flux_presence_fresh(e,now)){
            if(slot==FLUX_PRESENCE_MAX)slot=i;
            continue;
        }
        unsigned j=0;
        while(j<8&&e->call[j]==call[j])j++;
        if(j==8&&e->hz==hz&&e->source==source){
            e->heard_ms=now;if(e->sightings!=65535u)e->sightings++;
            return FLUX_PRESENCE_REPEAT;
        }
        if(now-e->heard_ms>=age){age=now-e->heard_ms;oldest=i;}
    }
    if(slot==FLUX_PRESENCE_MAX)slot=oldest;
    flux_presence_entry_t*e=&p->entry[slot];
    e->hz=hz;e->heard_ms=now;e->source=(uint8_t)source;e->sightings=1;
    for(unsigned j=0;j<8;j++)e->call[j]=call[j];
    if(++p->generation==0)p->generation=1;
    return FLUX_PRESENCE_NEW;
}
/* Most recent valid sighting on a specific channel; 0 frequency = any.
 * Historical label only, never the presumed identity of the current speaker. */
static inline const flux_presence_entry_t*flux_presence_latest(const flux_presence_t*p,
    uint32_t hz,uint32_t now){
    if(!p)return 0;
    const flux_presence_entry_t*best=0;
    for(unsigned i=0;i<FLUX_PRESENCE_MAX;i++){
        const flux_presence_entry_t*e=&p->entry[i];
        if(flux_presence_fresh(e,now)&&(!hz||hz==e->hz)&&
           (!best||now-e->heard_ms<now-best->heard_ms))best=e;
    }
    return best;
}
#endif
