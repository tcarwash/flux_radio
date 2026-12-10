/* SPDX-License-Identifier: MIT
 * Portable transient editor, independent of persistent settings and LCD. */
#ifndef FLUX_SETTINGS_EDIT_H
#define FLUX_SETTINGS_EDIT_H
#include "flux_settings.h"
typedef struct {
    uint8_t buf[16],kind,width,len,cursor,pending,index,ticks,negative;
} flux_settings_edit_t;
enum flux_edit_key { FLUX_EDIT_UP=10, FLUX_EDIT_DOWN, FLUX_EDIT_MENU, FLUX_EDIT_EXIT, FLUX_EDIT_STAR, FLUX_EDIT_OTHER };
enum flux_edit_action { FLUX_EDIT_CONTINUE, FLUX_EDIT_COMMIT, FLUX_EDIT_CANCEL };
void flux_edit_begin(flux_settings_edit_t *s,uint32_t id,const uint8_t *initial,uint32_t n,uint32_t negative);
uint32_t flux_edit_event(flux_settings_edit_t *s,uint32_t key);
void flux_edit_tick(flux_settings_edit_t *s);
uint32_t flux_edit_value(const flux_settings_edit_t *s);
uint32_t flux_edit_display(const flux_settings_edit_t *s,uint8_t out[16]);
/* Copy text up to first NUL, pad destination with zeros, uppercase callsign. */
void flux_edit_text(const flux_settings_edit_t *s,uint8_t *out,uint32_t n);
#endif
