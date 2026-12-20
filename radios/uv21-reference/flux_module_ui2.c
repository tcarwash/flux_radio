/* UV-21 module view/action adapter, U2M API2, ONLY native panel & keys.
 * Coherent module LCD 6-line compatibility model: 128x160 RGB565 portrait.
 * Each line is copied into a bounded static 21-column buffer (6px font).
 * No heap, no DMA/GP0, no UART polling, no TX, no NOR writes.
 * SPDX-License-Identifier: MIT */
#include "base.h"
#include "hw.h"
#include "flux_module_ui2.h"
#include "../../../c/common/flux_theme.h"

#define LINES 6u
#define COLS 21u
static char mod_text[LINES][COLS+1u];
static uint8_t mod_bar_num[LINES],mod_bar_den[LINES];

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
int flux_uv21_mod_key_poll(void) {
    keys_poll();
    key_event_t e;
    while(keys_pop(&e)) {
        if(e.kind==KEV_PRESS || e.kind==KEV_LONG || e.kind==KEV_REPEAT)
            return 1;
    }
    return 0;
}
