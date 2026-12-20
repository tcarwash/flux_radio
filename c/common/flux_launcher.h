/* Flux cross-target launcher: an app list separate from radio standby.
 * Extracted K6 behavior: ordered capabilities, wrap navigation, MENU
 * enters on a press only, EXIT returns to standby. Board owns dispatch.
 * Hardware, filesystem, allocation and RF independent. MIT. */
#ifndef FLUX_LAUNCHER_H
#define FLUX_LAUNCHER_H
#include <stdint.h>
#include "flux_app_nav.h"

enum { FLUX_LAUNCH_BASE=1u, FLUX_LAUNCH_SCAN=2u,
       FLUX_LAUNCH_DESIGNER=4u, FLUX_LAUNCH_DATA=8u,
       FLUX_LAUNCH_MODULES=16u };
enum { FLUX_LAUNCH_SETTINGS, FLUX_LAUNCH_MEMORIES, FLUX_LAUNCH_SURF,
       FLUX_LAUNCH_MODULE_BROWSER, FLUX_LAUNCH_RX_STATUS,
       FLUX_LAUNCH_SPECTRUM, FLUX_LAUNCH_INFO, FLUX_LAUNCH_PALETTE,
       FLUX_LAUNCH_THEME, FLUX_LAUNCH_AUDIO, FLUX_LAUNCH_LIGHT,
       FLUX_LAUNCH_DASHBOARD, FLUX_LAUNCH_DATA_STATUS, FLUX_LAUNCH_EXPLORE, FLUX_LAUNCH_EXPLORE_BANDS,
       FLUX_LAUNCH_SMART_SCAN, FLUX_LAUNCH_SNAPSHOT, FLUX_LAUNCH_COUNT };
enum { FLUX_LAUNCH_NONE, FLUX_LAUNCH_MOVED,
       FLUX_LAUNCH_OPEN, FLUX_LAUNCH_BACK };

typedef struct { const char *label; uint8_t action, need; } flux_launcher_entry_t;
/* Both native launchers consume this descriptor list. C action IDs stay
 * stable; Rust generation preserves existing K6 dispatch variants. */
static const flux_launcher_entry_t flux_launch_items[]={
#define FLUX_SHARED_ENTRY(action,label,need,k6) {label,FLUX_LAUNCH_##action,FLUX_LAUNCH_##need},
#define FLUX_UV21_ENTRY(action,label,need) {label,FLUX_LAUNCH_##action,FLUX_LAUNCH_##need},
#define FLUX_K6_ENTRY(label,k6)
#include "flux_launcher_catalog.def"
#undef FLUX_SHARED_ENTRY
#undef FLUX_UV21_ENTRY
#undef FLUX_K6_ENTRY
};
_Static_assert(sizeof flux_launch_items/sizeof *flux_launch_items==FLUX_LAUNCH_COUNT,
               "launcher descriptor count");
static inline unsigned flux_launcher_count(unsigned caps){
    unsigned n=0;
    for(unsigned i=0;i<FLUX_LAUNCH_COUNT;i++)
        if((caps&flux_launch_items[i].need)==flux_launch_items[i].need)n++;
    return n;
}
static inline const flux_launcher_entry_t *flux_launcher_at(unsigned row,unsigned caps){
    for(unsigned i=0;i<FLUX_LAUNCH_COUNT;i++){
        const flux_launcher_entry_t *p=&flux_launch_items[i];
        if((caps&p->need)!=p->need)continue;
        if(!row--)return p;
    }
    return 0;
}
/* Direct entry targets: no fabricated key events or diagnostic screen. */
static inline flux_app_id_t flux_launcher_target(unsigned action){
    switch(action){
        case FLUX_LAUNCH_SETTINGS:return FLUX_APP_SETTINGS;
        case FLUX_LAUNCH_MEMORIES:return FLUX_APP_MEMORIES;
        case FLUX_LAUNCH_MODULE_BROWSER:return FLUX_APP_MODULES;
        case FLUX_LAUNCH_RX_STATUS:return FLUX_APP_RX_STATUS;
        case FLUX_LAUNCH_INFO:return FLUX_APP_INFO;
        case FLUX_LAUNCH_SPECTRUM:return FLUX_APP_SPECTRUM;
        case FLUX_LAUNCH_PALETTE:return FLUX_APP_PALETTE;
        case FLUX_LAUNCH_DASHBOARD:return FLUX_APP_DASHBOARD;
        case FLUX_LAUNCH_EXPLORE:return FLUX_APP_EXPLORE;
        case FLUX_LAUNCH_EXPLORE_BANDS:return FLUX_APP_EXPLORE_BANDS;
        case FLUX_LAUNCH_SMART_SCAN:return FLUX_APP_SMART_SCAN;
        case FLUX_LAUNCH_SNAPSHOT:return FLUX_APP_SNAPSHOT;
        default:return FLUX_APP_LAUNCHER;
    }
}
static inline unsigned flux_launcher_key(unsigned *row,unsigned caps,flux_key_event_t e){
    if(!row)return FLUX_LAUNCH_NONE;
    unsigned n=flux_launcher_count(caps);
    if(!n||*row>=n)return FLUX_LAUNCH_NONE;
    if(e.kind!=FLUX_KEY_PRESS&&e.kind!=FLUX_KEY_REPEAT)return FLUX_LAUNCH_NONE;
    if(e.key==FLUX_KEY_UP||e.key==FLUX_KEY_DOWN){
        *row=(*row+(e.key==FLUX_KEY_UP?n-1u:1u))%n;
        return FLUX_LAUNCH_MOVED;
    }
    if(e.kind==FLUX_KEY_PRESS&&e.key==FLUX_KEY_MENU)return FLUX_LAUNCH_OPEN;
    if(e.kind==FLUX_KEY_PRESS&&e.key==FLUX_KEY_EXIT)return FLUX_LAUNCH_BACK;
    return FLUX_LAUNCH_NONE;
}
#endif
