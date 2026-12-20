/* Portable display contract, independent of RF and MCU. SPDX-License-Identifier: MIT */
#ifndef FLUX_DISPLAY_H
#define FLUX_DISPLAY_H
#include <stdint.h>

typedef enum {
    FLUX_PIXEL_NONE = 0, FLUX_PIXEL_MONO1, FLUX_PIXEL_GRAY4, FLUX_PIXEL_RGB565
} flux_pixel_format_t;
typedef enum {
    FLUX_UI_BG, FLUX_UI_TEXT, FLUX_UI_MUTED, FLUX_UI_ACCENT,
    FLUX_UI_SELECTED_BG, FLUX_UI_SELECTED_TEXT, FLUX_UI_RX, FLUX_UI_TX,
    FLUX_UI_WARNING, FLUX_UI_ROLE_COUNT
} flux_color_role_t;
typedef struct {
    uint16_t width, height; /* logical pixels after board rotation */
    uint8_t format, cell_w, cell_h; /* native default text metrics */
} flux_display_caps_t;
typedef struct { uint16_t x, y, w, h; } flux_rect_t;
typedef enum { FLUX_LAYOUT_COMPACT, FLUX_LAYOUT_EXPANDED } flux_layout_kind_t;
typedef struct {
    flux_layout_kind_t kind;
    flux_rect_t header, primary, secondary, detail, footer;
} flux_layout_t;

/* Drawing backend: native coordinates, native packed pixel value.
 * Backend consumes text before returning; clips text to rect, no retained pointer.
 * No heap, framebuffer, or transport is prescribed. */
typedef struct {
    void *ctx;
    void (*fill)(void *, flux_rect_t, uint16_t);
    void (*text)(void *, flux_rect_t, const char *, uint16_t, uint16_t);
    int (*present)(void *); /* 0 success, negative error */
} flux_display_ops_t;

int flux_display_valid(const flux_display_caps_t *caps);
int flux_display_layout(const flux_display_caps_t *caps, flux_layout_t *out);
int flux_display_clip(const flux_display_caps_t *caps, flux_rect_t *rect);
uint16_t flux_display_color(const flux_display_caps_t *caps, flux_color_role_t role);
/* A fixed six-line compatibility canvas: no new promises for old module binaries.
 * On larger displays a host may choose to render this region at a larger font. */
int flux_display_legacy_line(const flux_display_caps_t *caps, unsigned line, flux_rect_t *out);
/* A small shared VFO/status presentation. All strings are borrowed during render.
 * RX/TX/warning status must be explicit text, not just a color. */
typedef struct {
    const char *header, *primary, *secondary, *detail, *footer;
    uint8_t active_secondary;
    flux_color_role_t status_role;
} flux_status_view_t;
int flux_display_status(const flux_display_caps_t *caps, const flux_display_ops_t *ops,
                        const flux_status_view_t *view);
/* Shared screen chrome; callers draw the content between begin/end.
 * Layout uses logical display dimensions, clips the title and footer. */
int flux_screen_begin(const flux_display_caps_t *,const flux_display_ops_t *,
                      unsigned header_h,const char *title);
int flux_screen_row(const flux_display_caps_t *,const flux_display_ops_t *,
                    unsigned y,unsigned h,const char *text,unsigned style);
int flux_screen_end(const flux_display_caps_t *,const flux_display_ops_t *,
                    unsigned footer_h,const char *footer);
enum {FLUX_ROW_NORMAL,FLUX_ROW_SELECTED,FLUX_ROW_MUTED};
int flux_display_text(const flux_display_caps_t *caps, const flux_display_ops_t *ops,
                      flux_rect_t rect, const char *text,
                      flux_color_role_t fg, flux_color_role_t bg);
#endif
