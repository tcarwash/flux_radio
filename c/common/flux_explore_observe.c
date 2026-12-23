#include "flux_explore_observe.h"

void flux_ex_observer_init(flux_ex_observer_t *o){
    if(!o)return;
    for(unsigned i=0;i<FLUX_EX_OBS_SLOTS;i++)o->track[i].hz=0;
}
void flux_ex_observer_expire(flux_ex_observer_t *o,uint32_t now){
    if(!o)return;
    for(unsigned i=0;i<FLUX_EX_OBS_SLOTS;i++){
        flux_ex_track_t*t=&o->track[i];
        if(t->hz && now-t->last_ms<0x80000000u &&
           now-t->positive_ms>FLUX_EX_OBS_MAX_GAP_MS)t->hz=0;
    }
}
int flux_ex_observe(flux_ex_observer_t *o,ex_t *e,uint32_t hz,uint32_t now,
                    unsigned state,int dbm){
    if(!o||!e||!hz||state>FLUX_EX_PRESENT||
       (state==FLUX_EX_PRESENT&&(dbm< -200||dbm>50)))return 0;
    flux_ex_observer_expire(o,now);
    flux_ex_track_t *best=0,*free=0;
    uint32_t distance=FLUX_EX_OBS_MATCH_HZ+1u;
    for(unsigned i=0;i<FLUX_EX_OBS_SLOTS;i++){
        flux_ex_track_t*t=&o->track[i];
        if(!t->hz){if(!free)free=t;continue;}
        uint32_t d=t->hz>hz?t->hz-hz:hz-t->hz;
        if(d<distance&&(state==FLUX_EX_PRESENT||!d)){best=t;distance=d;}
    }
    if(!best){
        if(state!=FLUX_EX_PRESENT||!free)return 0;
        free->hz=hz;free->first_ms=free->last_ms=free->positive_ms=now;
        free->level=(int16_t)dbm;free->positives=1;free->negatives=0;
        (void)ex_seen(e,hz,now,dbm);
        return 0;
    }
    uint32_t dt=now-best->last_ms;
    if(!dt||dt>=0x80000000u)return 0;
    best->last_ms=now;
    if(state==FLUX_EX_UNKNOWN){best->negatives=0;return 0;}
    if(state==FLUX_EX_PRESENT){
        best->positive_ms=now;best->negatives=0;
        if(best->positives<255)best->positives++;
        if(dbm>best->level)best->level=(int16_t)dbm;
        return 0;
    }
    if(++best->negatives<2)return 0;
    uint32_t duration=best->positive_ms-best->first_ms;
    int complete=best->positives>=2&&duration&&duration<0x80000000u;
    if(complete)
        complete=ex_over(e,best->hz,best->first_ms,duration,best->level)!=0;
    best->hz=0;
    return complete;
}
