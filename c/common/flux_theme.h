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
/* FPA1: magic + seven RGB565 big-endian roles + CRC16-XMODEM.
 * Decode into caller storage without changing active theme. */
#define FLUX_PALETTE_ASSET_BYTES 20u
int flux_theme_palette_decode(uint16_t colors[FLUX_THEME_DESIGN_ROLE_COUNT],
                              const uint8_t *data,unsigned n);
int flux_theme_custom_set(const uint16_t colors[FLUX_THEME_DESIGN_ROLE_COUNT]);
/* FPL1: FPA1 palette plus a bounded portrait projection of K6 widgets.
 * 4-byte magic, 14 palette bytes, flags, xA,xB,fontA,fontB, 8 marker
 * rows, CRC16. Font 1=compact (6x10), 2=large (10x20).
 * No executable content, arbitrary pixel layers or persistent writes. */
#define FLUX_LAYOUT_ASSET_BYTES 33u
typedef struct {
    uint8_t flags,x[2],font[2],marker[8];
} flux_theme_layout_t;
typedef struct {
    uint16_t colors[FLUX_THEME_DESIGN_ROLE_COUNT];
    flux_theme_layout_t layout;
} flux_theme_design_t;
void flux_theme_layout_default(flux_theme_layout_t *l);
int flux_theme_design_decode(flux_theme_design_t *out,const uint8_t *b,unsigned n);
void flux_theme_custom_reset(void);
unsigned flux_theme_custom_active(void);
uint32_t flux_theme_generation(void);
#endif
