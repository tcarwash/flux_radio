/* Shared foreground navigation policy; no radio, drawing or storage I/O. MIT */
#ifndef FLUX_APP_NAV_H
#define FLUX_APP_NAV_H
#include "flux_input.h"

typedef enum {
    FLUX_APP_HOME, FLUX_APP_RX_STATUS, FLUX_APP_INFO, FLUX_APP_SPECTRUM,
    FLUX_APP_MODULES, FLUX_APP_SETTINGS, FLUX_APP_MEMORIES,
    FLUX_APP_SNAPSHOT, FLUX_APP_PALETTE, FLUX_APP_EXPLORE, FLUX_APP_EXPLORE_BANDS, FLUX_APP_SMART_SCAN, FLUX_APP_DASHBOARD, FLUX_APP_LAUNCHER, FLUX_APP_COUNT,
    FLUX_APP_LEAVE=255
} flux_app_id_t;

/* The current portable home layout. In-place actions remain backend-owned. */
enum {
    FLUX_HOME_RX_STATUS, FLUX_HOME_SPECTRUM, FLUX_HOME_INFO,
    FLUX_HOME_SURF, FLUX_HOME_AUDIO, FLUX_HOME_THEME, FLUX_HOME_LIGHT,
    FLUX_HOME_COUNT
};
static inline flux_app_id_t flux_app_home_target(unsigned row){
    switch(row){
        case FLUX_HOME_RX_STATUS:return FLUX_APP_RX_STATUS;
        case FLUX_HOME_SPECTRUM:return FLUX_APP_SPECTRUM;
        case FLUX_HOME_INFO:return FLUX_APP_INFO;
        case FLUX_HOME_SURF:return FLUX_APP_LEAVE;
        default:return FLUX_APP_HOME;
    }
}
/* Repeats cannot enter a new screen. Home/VFO edit and settings edit
 * get first refusal on their keys before the adapter calls this policy. */
static inline flux_app_id_t flux_app_info_target(flux_app_id_t current,flux_key_event_t e){
    if(current!=FLUX_APP_INFO||e.kind!=FLUX_KEY_PRESS)return current;
    switch(e.key){
        case FLUX_KEY_MENU:return FLUX_APP_MODULES;
        case '0':return FLUX_APP_SETTINGS;
        case '1':return FLUX_APP_MEMORIES;
        case '2':return FLUX_APP_SNAPSHOT;
        case '3':return FLUX_APP_PALETTE;
        case '4':return FLUX_APP_EXPLORE;
        case '5':return FLUX_APP_EXPLORE_BANDS;
        case '6':return FLUX_APP_SMART_SCAN;
        case '7':return FLUX_APP_DASHBOARD;
        default:return current;
    }
}
static inline flux_app_id_t flux_app_parent(flux_app_id_t current){
    if(current==FLUX_APP_HOME)return FLUX_APP_LEAVE;
    if(current==FLUX_APP_LAUNCHER)return FLUX_APP_HOME;
    if(current>=FLUX_APP_MODULES&&current<FLUX_APP_LAUNCHER)return FLUX_APP_LAUNCHER;
    if(current==FLUX_APP_RX_STATUS||current==FLUX_APP_INFO||current==FLUX_APP_SPECTRUM)
        return FLUX_APP_LAUNCHER;
    return FLUX_APP_LEAVE;
}
/* Synchronous spectrum has exclusive RF/arena ownership. Other screens
 * may use bounded serial status and receive audio service. Module catalog
 * borrows arena scratch only until transition or external session handoff. */
static inline int flux_app_background_rx(flux_app_id_t current){
    return current==FLUX_APP_INFO||current==FLUX_APP_LAUNCHER||current==FLUX_APP_DASHBOARD||(current>=FLUX_APP_MODULES&&current<FLUX_APP_EXPLORE);
}
#endif
