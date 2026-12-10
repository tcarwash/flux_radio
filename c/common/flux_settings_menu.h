/* Portable metadata adapter; no hardware addresses or target struct layout. */
#ifndef FLUX_SETTINGS_MENU_H
#define FLUX_SETTINGS_MENU_H
#include "flux_settings.h"
#include <stddef.h>
#define FLUX_SETTINGS_CAP_DESIGNER 1u
#define GROUP(n,id,label) FLUX_GROUP_##n=id,
enum flux_settings_group {FLUX_SETTINGS_GROUPS(GROUP) FLUX_GROUP_COUNT=7};
#undef GROUP
static inline const char *flux_setting_label(uint32_t id){
#define LABEL(n,s) s,
    static const char *const labels[]={FLUX_SETTINGS_LABELS(LABEL)};
#undef LABEL
    return id<FLUX_SETTING_COUNT?labels[id]:NULL;
}
static inline const char *flux_settings_group_label(uint32_t id){
#define LABEL(n,id,s) s,
    static const char *const labels[]={FLUX_SETTINGS_GROUPS(LABEL)};
#undef LABEL
    return id<FLUX_GROUP_COUNT?labels[id]:NULL;
}
/* Enumerate a capability-filtered group, preserving original order. Invalid
 * group or position returns COUNT, never an unchecked setting ID. */
static inline uint32_t flux_settings_group_item(uint32_t group,uint32_t index,uint32_t caps){
    typedef struct{uint8_t group,id,required;} row;
#define ITEM(g,n,c) {FLUX_GROUP_##g,FLUX_SETTING_##n,c},
    static const row rows[]={FLUX_SETTINGS_GROUP_ITEMS(ITEM)};
#undef ITEM
    if(group>=FLUX_GROUP_COUNT)return FLUX_SETTING_COUNT;
    for(unsigned i=0;i<sizeof rows/sizeof *rows;i++)
        if(rows[i].group==group&&(rows[i].required&caps)==rows[i].required){if(index==0)return rows[i].id;index--;}
    return FLUX_SETTING_COUNT;
}
#endif
