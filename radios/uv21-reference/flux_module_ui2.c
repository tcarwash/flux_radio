/* UV-21 module view/action adapter, U2M API2/API3, ONLY native panel & keys.
 * Coherent module LCD 6-line compatibility model: 128x160 RGB565 portrait,
 * plus append-only RGB565 row streaming and FLUX_KEY_* identity.
 * No heap, no DMA/GP0, no UART polling, no RF/PA writes, no flash writes.
 * SPDX-License-Identifier: MIT */
#include "base.h"
#include "hw.h"
#include "flux_module_ui2.h"
#include "../../../c/common/flux_theme.h"

#define LINES 6u
#define COLS 21u
static char mod_text[LINES][COLS+1u];
static uint8_t mod_bar_num[LINES],mod_bar_den[LINES];

int keys_held_key(void);

static int map_uv21_key(unsigned k) {
    static const uint8_t side_map[3] = {20u, 19u, 22u}; /* BOT->SIDE2, TOP->SIDE1, MID->SIDE3 */
    return k <= 17u ? (int)k : (k <= 20u ? (int)side_map[k - 18u] : -1);
}

void flux_uv21_mod_ui_reset(void) {
    for(unsigned i=0;i<LINES;i++) {
        mod_text[i][0]=0;
        mod_bar_num[i]=0;
        mod_bar_den[i]=0;
    }
}
void flux_uv21_mod_ui_text(unsigned line,const char *s) {
    if(line>=LINES || !s)return;
    unsigned i=0;
    while(i<COLS && s[i]) {mod_text[line][i]=s[i];i++;}
    mod_text[line][i]=0;
}
void flux_uv21_mod_ui_bar(unsigned line,uint32_t done,uint32_t total) {
    if(line>=LINES)return;
    if(!total) {mod_bar_num[line]=0;mod_bar_den[line]=0;return;}
    /* Quantize to 8-bit units now, avoiding large persistent state. */
    if(done>total)done=total;
    mod_bar_num[line]=(uint8_t)((done*255u)/total);
    mod_bar_den[line]=255;
}
int flux_uv21_mod_ui_flush(void) {
    const uint16_t bg=flux_theme_color(FLUX_UI_BG);
    const uint16_t fg=flux_theme_color(FLUX_UI_TEXT);
    const uint16_t accent=flux_theme_color(FLUX_UI_ACCENT);
    const uint16_t headbg=flux_theme_color(FLUX_UI_SELECTED_BG);
    const uint16_t headfg=flux_theme_color(FLUX_UI_SELECTED_TEXT);
    panel_fill(0,0,LCD_W,LCD_H,bg);
    for(unsigned i=0;i<LINES;i++) {
        unsigned y=4u+i*24u;
        if(i==0u) {
            panel_fill(0,y-3u,LCD_W,21u,headbg);
            if(mod_text[i][0])text_draw(2,y,mod_text[i],headfg,headbg,1);
        } else if(mod_text[i][0]) {
            text_draw(2,y,mod_text[i],fg,bg,1);
        }
        if(mod_bar_den[i]) {
            panel_fill(4,y+13u,120u,5u,headbg);
            uint32_t width=(uint32_t)120u*mod_bar_num[i]/255u;
            if(width)panel_fill(4,y+13u,(int)width,5u,accent);
        }
    }
    return 0;
}
static int pop_mod_key(void) {
    keys_poll();
    key_event_t e;
    while(keys_pop(&e)) {
        if(e.kind==KEV_PRESS || e.kind==KEV_LONG || e.kind==KEV_REPEAT)
            return (int)e.key;
    }
    return -1;
}
int flux_uv21_mod_key_poll(void) {
    return pop_mod_key() >= 0;
}
int flux_uv21_mod_key_identity(void) {
    int k = pop_mod_key();
    if(k < 0) k = keys_held_key();
    return k >= 0 ? map_uv21_key((unsigned)k) : -1;
}
int flux_uv21_mod_ui_rgb565_row(unsigned x,unsigned y,const uint16_t *px,unsigned w) {
    if(!px || !w || x>=(unsigned)LCD_W || y>=(unsigned)LCD_H || w>(unsigned)LCD_W-x)
        return -1;
    panel_window((int)x,(int)y,(int)w,1);
    panel_put(px,(int)w);
    panel_end();
    return 0;
}
