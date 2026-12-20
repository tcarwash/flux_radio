/* SPDX-License-Identifier: MIT */
#include "flux_display.h"
#ifdef FLUX_ENABLE_RGB565_THEMES
#include "flux_theme.h"
#endif

int flux_display_valid(const flux_display_caps_t *c) {
    return c && c->width && c->height && c->cell_w && c->cell_h &&
           c->cell_w <= c->width && c->cell_h <= c->height &&
           c->format >= FLUX_PIXEL_MONO1 && c->format <= FLUX_PIXEL_RGB565;
}

int flux_display_clip(const flux_display_caps_t *c, flux_rect_t *r) {
    if (!flux_display_valid(c) || !r || !r->w || !r->h ||
        r->x >= c->width || r->y >= c->height) return 0;
    if (r->w > c->width - r->x) r->w = c->width - r->x;
    if (r->h > c->height - r->y) r->h = c->height - r->y;
    return 1;
}

static flux_rect_t row(const flux_display_caps_t *c, uint16_t y, uint16_t h) {
    flux_rect_t r = {0, y, c->width, h};
    return r;
}

int flux_display_layout(const flux_display_caps_t *c, flux_layout_t *out) {
    if (!flux_display_valid(c) || !out || c->width < 12u * c->cell_w ||
        c->height < 5u * c->cell_h) return 0;
    const uint16_t h = c->cell_h;
    const int expanded = c->width >= 20u * c->cell_w && c->height >= 9u * h;
    out->kind = expanded ? FLUX_LAYOUT_EXPANDED : FLUX_LAYOUT_COMPACT;
    out->header = row(c, 0, h);
    out->primary = row(c, h, 2u * h);
    out->secondary = row(c, 3u * h, expanded ? 2u * h : h);
    const uint16_t top = expanded ? 5u * h : 4u * h;
    const uint16_t foot = c->height - h;
    out->detail = row(c, top, foot - top);
    out->footer = row(c, foot, h);
    return 1;
}

uint16_t flux_display_color(const flux_display_caps_t *c, flux_color_role_t role) {
    /* Mono 0=background, 1=ink; selected uses inverted foreground/background.
     * Never use color as the sole indication of RX, TX, warning or selection. */
    static const uint8_t mono[] = {0,1,1,1,1,0,1,1,1};
    static const uint8_t gray[] = {0,15,9,13,15,0,15,15,15};
#ifndef FLUX_ENABLE_RGB565_THEMES
    static const uint16_t rgb[] = {0x08c4,0xf7bf,0x9d35,0x4e7b,0x24af,0xffff,0x5ee8,0xfa49,0xfde0};
#endif
    if (!flux_display_valid(c) || (unsigned)role >= FLUX_UI_ROLE_COUNT) return 0;
    if (c->format == FLUX_PIXEL_MONO1) return mono[role];
    if (c->format == FLUX_PIXEL_GRAY4) return gray[role];
#ifdef FLUX_ENABLE_RGB565_THEMES
    return flux_theme_color(role);
#else
    return rgb[role];
#endif
}

int flux_display_legacy_line(const flux_display_caps_t *c, unsigned line, flux_rect_t *out) {
    if (!flux_display_valid(c) || !out || line >= 6 ||
        c->width < 21u * c->cell_w || c->height < 6u * c->cell_h) return 0;
    *out = row(c, line * c->cell_h, c->cell_h);
    return 1;
}

int flux_display_text(const flux_display_caps_t *c, const flux_display_ops_t *ops,
                      flux_rect_t r, const char *text,
                      flux_color_role_t fg, flux_color_role_t bg) {
    if (!ops || !ops->text || !text || (unsigned)fg >= FLUX_UI_ROLE_COUNT ||
        (unsigned)bg >= FLUX_UI_ROLE_COUNT || !flux_display_clip(c, &r)) return 0;
    ops->text(ops->ctx, r, text, flux_display_color(c, fg), flux_display_color(c, bg));
    return 1;
}

int flux_display_status(const flux_display_caps_t *c, const flux_display_ops_t *ops,
                        const flux_status_view_t *v) {
    flux_layout_t l;
    if (!ops || !ops->fill || !ops->text || !ops->present || !v ||
        !v->header || !v->primary || !v->secondary || !v->detail || !v->footer ||
        v->active_secondary > 1 || (unsigned)v->status_role >= FLUX_UI_ROLE_COUNT ||
        !flux_display_layout(c, &l)) return -1;
    ops->fill(ops->ctx, (flux_rect_t){0,0,c->width,c->height},
              flux_display_color(c, FLUX_UI_BG));
    flux_display_text(c, ops, l.header, v->header, v->status_role, FLUX_UI_BG);
    flux_display_text(c, ops, l.primary, v->primary,
                      v->active_secondary ? FLUX_UI_TEXT : FLUX_UI_SELECTED_TEXT,
                      v->active_secondary ? FLUX_UI_BG : FLUX_UI_SELECTED_BG);
    flux_display_text(c, ops, l.secondary, v->secondary,
                      v->active_secondary ? FLUX_UI_SELECTED_TEXT : FLUX_UI_TEXT,
                      v->active_secondary ? FLUX_UI_SELECTED_BG : FLUX_UI_BG);
    if (l.detail.h >= c->cell_h)
        flux_display_text(c, ops, l.detail, v->detail, FLUX_UI_MUTED, FLUX_UI_BG);
    flux_display_text(c, ops, l.footer, v->footer, FLUX_UI_TEXT, FLUX_UI_BG);
    return ops->present(ops->ctx);
}

int flux_screen_row(const flux_display_caps_t*c,const flux_display_ops_t*o,
                    unsigned y,unsigned h,const char*text,unsigned style){
    if(!c||y>65535u||h>65535u||style>FLUX_ROW_MUTED)return 0;
    return flux_display_text(c,o,(flux_rect_t){0,(uint16_t)y,c->width,(uint16_t)h},text,
        style==FLUX_ROW_SELECTED?FLUX_UI_SELECTED_TEXT:
        style==FLUX_ROW_MUTED?FLUX_UI_MUTED:FLUX_UI_TEXT,
        style==FLUX_ROW_SELECTED?FLUX_UI_SELECTED_BG:FLUX_UI_BG);
}
int flux_screen_begin(const flux_display_caps_t*c,const flux_display_ops_t*o,
                      unsigned h,const char*title){
    if(!flux_display_valid(c)||!o||!o->fill||!o->text||!title||
       !h||h>c->height)return 0;
    o->fill(o->ctx,(flux_rect_t){0,0,c->width,c->height},flux_display_color(c,FLUX_UI_BG));
    return flux_screen_row(c,o,0,h,title,FLUX_ROW_SELECTED);
}
int flux_screen_end(const flux_display_caps_t*c,const flux_display_ops_t*o,
                    unsigned h,const char*footer){
    if(!flux_display_valid(c)||!o||!o->present||!h||h>c->height||
       !flux_screen_row(c,o,c->height-h,h,footer,FLUX_ROW_MUTED))return -1;
    return o->present(o->ctx);
}
