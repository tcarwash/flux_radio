/* SPDX-License-Identifier: MIT */
#include <assert.h>
#include "flux_display.h"
#include "display_profile.h"
#include "k6_mod.h"

static int calls;
static void text(void *ctx, flux_rect_t r, const char *s, uint16_t fg, uint16_t bg) {
    assert(ctx == &calls && s[0] == 'A');
    assert(r.x == 120 && r.y == 60 && r.w == 8 && r.h == 4);
    assert(fg == 0 && bg == 1);
    ++calls;
}
static void check_layout(const flux_display_caps_t *c, flux_layout_kind_t kind) {
    flux_layout_t l;
    assert(flux_display_layout(c, &l) && l.kind == kind);
    const flux_rect_t regions[] = {l.header,l.primary,l.secondary,l.detail,l.footer};
    unsigned y = 0;
    for (unsigned i = 0; i < 5; ++i) {
        assert(regions[i].x == 0 && regions[i].w == c->width);
        assert(regions[i].y == y);
        y += regions[i].h;
    }
    assert(y == c->height);
}
typedef struct {
    const flux_display_caps_t *caps;
    unsigned fills, texts, presents, selected;
    int result;
} mock_t;
static void mock_fill(void *ctx, flux_rect_t r, uint16_t color) {
    mock_t *m = ctx;
    assert(r.x == 0 && r.y == 0 && r.w == m->caps->width && r.h == m->caps->height);
    assert(color == flux_display_color(m->caps, FLUX_UI_BG));
    ++m->fills;
}
static void mock_text(void *ctx, flux_rect_t r, const char *s, uint16_t fg, uint16_t bg) {
    mock_t *m = ctx;
    assert(r.w && r.h && r.x + r.w <= m->caps->width && r.y + r.h <= m->caps->height);
    assert(s && *s);
    if (bg == flux_display_color(m->caps, FLUX_UI_SELECTED_BG)) {
        assert(fg == flux_display_color(m->caps, FLUX_UI_SELECTED_TEXT));
        assert(s[0] == 'B');
        ++m->selected;
    }
    ++m->texts;
}
static int mock_present(void *ctx) {
    mock_t *m = ctx;
    ++m->presents;
    return m->result;
}
static void check_view(const flux_display_caps_t *c, unsigned expected_texts) {
    mock_t m = {c,0,0,0,0,-7};
    flux_display_ops_t ops = {&m,mock_fill,mock_text,mock_present};
    flux_status_view_t v = {"RX FM","A 146.520","B 443.500","S5","MENU",1,FLUX_UI_RX};
    assert(flux_display_status(c,&ops,&v) == -7);
    assert(m.fills == 1 && m.texts == expected_texts && m.presents == 1 && m.selected == 1);
    v.active_secondary = 2;
    assert(flux_display_status(c,&ops,&v) == -1 && m.fills == 1);
}
int main(void) {
    const flux_display_caps_t *k = &flux_display_k6;
    assert(k->width == KM_LCD_WIDTH && k->height == KM_LCD_HEIGHT);
    assert(k->cell_w == KM_LCD_CELL_W && k->cell_h == KM_LCD_CELL_H);
    check_layout(k, FLUX_LAYOUT_COMPACT);
    const flux_display_caps_t portrait = {128,160,FLUX_PIXEL_RGB565,6,10};
    const flux_display_caps_t landscape = {240,135,FLUX_PIXEL_RGB565,8,12};
    const flux_display_caps_t gray = {96,64,FLUX_PIXEL_GRAY4,6,10};
    const flux_display_caps_t minimum = {72,50,FLUX_PIXEL_MONO1,6,10};
    const flux_display_caps_t tiny = {24,16,FLUX_PIXEL_MONO1,6,10};
    const flux_display_caps_t invalid = {128,64,0,6,10};
    flux_layout_t l;
    check_layout(&portrait, FLUX_LAYOUT_EXPANDED);
    check_layout(&landscape, FLUX_LAYOUT_EXPANDED);
    check_layout(&gray, FLUX_LAYOUT_COMPACT);
    check_layout(&minimum, FLUX_LAYOUT_COMPACT);
    check_view(k, 5);
    check_view(&portrait, 5);
    check_view(&landscape, 5);
    check_view(&gray, 5);
    check_view(&minimum, 4);
    assert(!flux_display_layout(&tiny, &l) && !flux_display_layout(&invalid, &l));
    assert(!flux_display_layout(k, 0) && !flux_display_valid(0));
    flux_rect_t r;
    for (unsigned i = 0; i < KM_LCD_LINES; ++i) {
        assert(flux_display_legacy_line(k, i, &r));
        assert(r.y == i * KM_LCD_CELL_H && r.h == KM_LCD_CELL_H && r.w == KM_LCD_WIDTH);
        assert(flux_display_legacy_line(&portrait, i, &r));
    }
    assert(!flux_display_legacy_line(k, KM_LCD_LINES, &r));
    assert(!flux_display_legacy_line(&gray, 0, &r));
    assert(flux_display_color(k, FLUX_UI_TEXT) == 1);
    assert(flux_display_color(k, FLUX_UI_SELECTED_TEXT) == 0);
    assert(flux_display_color(&gray, FLUX_UI_MUTED) < flux_display_color(&gray, FLUX_UI_TEXT));
    assert(flux_display_color(&portrait, FLUX_UI_RX) != flux_display_color(&portrait, FLUX_UI_TX));
    assert(flux_display_color(k, FLUX_UI_ROLE_COUNT) == 0);
    flux_display_ops_t ops = {&calls, 0, text, 0};
    r = (flux_rect_t){120,60,65535,65535};
    assert(flux_display_text(k,&ops,r,"A",FLUX_UI_SELECTED_TEXT,FLUX_UI_SELECTED_BG));
    assert(calls == 1);
    assert(!flux_display_text(k,&ops,(flux_rect_t){128,0,1,1},"A",FLUX_UI_TEXT,FLUX_UI_BG));
    assert(!flux_display_text(k,&ops,r,0,FLUX_UI_TEXT,FLUX_UI_BG));
    assert(!flux_display_text(k,&ops,r,"A",FLUX_UI_ROLE_COUNT,FLUX_UI_BG));
    assert(calls == 1);
    return 0;
}
