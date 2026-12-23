/* SPDX-License-Identifier: MIT */
#include "flux_settings.h"
#include <limits.h>
typedef struct {int8_t lo,hi;uint8_t policy,edit_floor;} descriptor;
#define ROW(n,p,l,h,f,e) {l,h,p,(uint8_t)((e<<2)|(f+1))},
static const descriptor rows[]={FLUX_SETTINGS_ROWS(ROW)};
#undef ROW
_Static_assert(sizeof rows / sizeof *rows==FLUX_SETTING_COUNT,"settings table length");
uint32_t flux_setting_adjust(uint32_t id,int32_t cur,uint32_t up,int32_t *next){
    if(!next)return FLUX_POLICY_NONE;
    *next=cur;
    if(id>=FLUX_SETTING_COUNT)return FLUX_POLICY_NONE;
    const descriptor *d=&rows[id];
    if(d->policy==FLUX_POLICY_CLAMP){
        /* Preserve one-sided clamp for out-of-domain legacy values. Avoid UB. */
        *next=up?(cur>=d->hi?d->hi:cur+1):(cur<=d->lo?d->lo:cur-1);
    }else if(d->policy==FLUX_POLICY_TOGGLE){
        *next=(int32_t)(1u-(uint32_t)cur);
    }
    return d->policy;
}
int32_t flux_setting_floor(uint32_t id){return id<FLUX_SETTING_COUNT?(int32_t)(rows[id].edit_floor&3)-1:0;}
uint32_t flux_setting_editor(uint32_t id){return id<FLUX_SETTING_COUNT?rows[id].edit_floor>>2:255;}
uint32_t flux_menu_action(uint32_t id,uint32_t editing,uint32_t key,uint32_t event){
    if(event!=FLUX_MENU_SINGLE&&event!=FLUX_MENU_REPEAT)return FLUX_MENU_NONE;
    if(id>FLUX_SETTING_COUNT)return FLUX_MENU_NONE;
    if(id==FLUX_SETTING_COUNT){
        if(key==FLUX_MENU_UP)return FLUX_MENU_PREV;
        if(key==FLUX_MENU_DOWN)return FLUX_MENU_NEXT;
        if(event!=FLUX_MENU_SINGLE)return FLUX_MENU_NONE;
        return key==FLUX_MENU_SELECT?FLUX_MENU_OPEN_GROUP:key==FLUX_MENU_EXIT?FLUX_MENU_LEAVE:FLUX_MENU_NONE;
    }
    uint32_t e=flux_setting_editor(id);
    /* Dedicated editors own keys while editing, not the generic reducer. */
    if(editing&&e>=FLUX_EDITOR_OFFSET&&e<=FLUX_EDITOR_LONGITUDE)return FLUX_MENU_NONE;
    if(key==FLUX_MENU_UP||key==FLUX_MENU_DOWN){
        if(!editing)return key==FLUX_MENU_UP?FLUX_MENU_PREV:FLUX_MENU_NEXT;
        if(e==FLUX_EDITOR_INFO)return FLUX_MENU_INFO;
        if(e==FLUX_EDITOR_RESET)return FLUX_MENU_NONE;
        return key==FLUX_MENU_UP?FLUX_MENU_ADJUST_UP:FLUX_MENU_ADJUST_DOWN;
    }
    if(event!=FLUX_MENU_SINGLE)return FLUX_MENU_NONE;
    if(key==FLUX_MENU_ZERO&&editing&&e==FLUX_EDITOR_SCALAR)return FLUX_MENU_FLOOR;
    if(key==FLUX_MENU_SELECT)return !editing?FLUX_MENU_BEGIN:e==FLUX_EDITOR_RESET?FLUX_MENU_RESET:FLUX_MENU_COMMIT;
    if(key==FLUX_MENU_EXIT)return editing?FLUX_MENU_CANCEL:FLUX_MENU_PARENT;
    return FLUX_MENU_NONE;
}
