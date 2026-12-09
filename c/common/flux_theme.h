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

/* Seven semantic source roles from portable Designer, fixed ordering.
 * RGB565 is packed big-endian on the UART wire; values are host-native here.
 * Custom palettes are RAM ONLY; no flash and no signed module ABI change. */
enum { FLUX_THEME_DESIGN_BG, FLUX_THEME_DESIGN_TEXT, FLUX_THEME_DESIGN_ACCENT,
       FLUX_THEME_DESIGN_MUTED, FLUX_THEME_DESIGN_SIGNAL,
       FLUX_THEME_DESIGN_WATERFALL, FLUX_THEME_DESIGN_WARNING,
       FLUX_THEME_DESIGN_ROLE_COUNT };
unsigned flux_theme_current(void);
int flux_theme_select(unsigned id);
const char *flux_theme_name(unsigned id);
uint16_t flux_theme_color(flux_color_role_t role);
uint16_t flux_theme_waterfall(uint8_t intensity);
int flux_theme_custom_set(const uint16_t colors[FLUX_THEME_DESIGN_ROLE_COUNT]);
void flux_theme_custom_reset(void);
unsigned flux_theme_custom_active(void);
uint32_t flux_theme_generation(void);
#endif
