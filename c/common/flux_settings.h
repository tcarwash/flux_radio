/* Portable, side-effect-free settings policy and navigation. SPDX-License-Identifier: MIT */
#ifndef FLUX_SETTINGS_H
#define FLUX_SETTINGS_H
#include <stdint.h>
#include "flux_settings_schema.h"
/* Return the policy and candidate value; target owns dynamic domains and apply. */
uint32_t flux_setting_adjust(uint32_t id,int32_t current,uint32_t up,int32_t *next);
int32_t flux_setting_floor(uint32_t id);
uint32_t flux_setting_editor(uint32_t id);
enum flux_menu_key { FLUX_MENU_OTHER, FLUX_MENU_UP, FLUX_MENU_DOWN, FLUX_MENU_SELECT, FLUX_MENU_EXIT, FLUX_MENU_ZERO };
enum flux_menu_event { FLUX_MENU_IGNORED, FLUX_MENU_SINGLE, FLUX_MENU_REPEAT };
enum flux_menu_action { FLUX_MENU_NONE, FLUX_MENU_PREV, FLUX_MENU_NEXT, FLUX_MENU_OPEN_GROUP, FLUX_MENU_LEAVE, FLUX_MENU_BEGIN, FLUX_MENU_COMMIT, FLUX_MENU_CANCEL, FLUX_MENU_PARENT, FLUX_MENU_ADJUST_UP, FLUX_MENU_ADJUST_DOWN, FLUX_MENU_FLOOR, FLUX_MENU_INFO, FLUX_MENU_RESET };
/* Group selection uses id=COUNT, item mode uses stable ID. No RF/storage calls. */
uint32_t flux_menu_action(uint32_t id,uint32_t editing,uint32_t key,uint32_t event);
#endif
