/* Portable color themes. RGB565 only; mono/gray behavior remains unchanged.
 * Themes are RAM-selectable and are never written to persistent device storage.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_THEME_H
#define FLUX_THEME_H
#include <stdint.h>
#include "flux_display.h"
typedef enum {
    FLUX_THEME_DARK = 0,
    FLUX_THEME_AMBER,
    FLUX_THEME_ICE,
    FLUX_THEME_CONTRAST,
    FLUX_THEME_COUNT
} flux_theme_id_t;

unsigned flux_theme_current(void);
int flux_theme_select(unsigned id);
const char *flux_theme_name(unsigned id);
uint16_t flux_theme_color(flux_color_role_t role);
uint16_t flux_theme_waterfall(uint8_t intensity);
#endif
