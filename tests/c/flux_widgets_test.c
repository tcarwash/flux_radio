/* SPDX-License-Identifier: MIT */
#include <assert.h>
#include <string.h>
#include "flux_widgets.h"

static uint16_t pixels[16][16];
static unsigned calls,presents;
static char last_text[32];
static const flux_display_caps_t small={16,16,FLUX_PIXEL_GRAY4,1,2};
static void fill(void *ctx,flux_rect_t r,uint16_t col) {
    (void)ctx;
    assert(r.w && r.h && r.x+r.w<=16 && r.y+r.h<=16);
    for(unsigned y=r.y;y<r.y+r.h;++y)
        for(unsigned x=r.x;x<r.x+r.w;++x) pixels[y][x]=col;
    ++calls;
}
static void text(void *ctx,flux_rect_t r,const char *s,uint16_t fg,uint16_t bg) {
    assert(s && *s);
    if(strlen(s)<sizeof(last_text))strcpy(last_text,s);
    (void)fg;
    fill(ctx,r,bg);
}
static unsigned scale_calls;
static void scaled(void *ctx,flux_rect_t r,const char *s,uint16_t fg,uint16_t bg,uint8_t scale) {
    assert(scale==2);
    ++scale_calls;
    text(ctx,r,s,fg,bg);
}
static int present(void *ctx) { (void)ctx; ++presents; return -17; }

int main(void) {
    const flux_display_ops_t ops={0,fill,text,present};
    const flux_display_caps_t color={128,160,FLUX_PIXEL_RGB565,6,10};
    const flux_display_caps_t mono={128,64,FLUX_PIXEL_MONO1,6,10};
    assert(flux_font_scale(&color,(flux_rect_t){0,0,128,20},"A 146.520",2)==2);
    assert(flux_font_scale(&color,(flux_rect_t){0,0,128,10},"A 146.520",2)==1);
    assert(flux_font_scale(&color,(flux_rect_t){0,0,20,20},"A 146.520",2)==0);
    assert(flux_font_scale(&color,(flux_rect_t){0,0,128,20},"",2)==0);
    assert(flux_waterfall_color(&mono,127)==0 && flux_waterfall_color(&mono,128)==1);
    for(unsigned v=0;v<256;++v) assert(flux_waterfall_color(&small,v)==v/16);
    assert(flux_waterfall_color(&color,0)!=flux_waterfall_color(&color,255));

    const uint8_t bins[]={0,0,255,0,0,128,0,0};
    flux_spectrum_t s={bins,8};
    assert(flux_widget_spectrum(&small,&ops,(flux_rect_t){0,0,4,8},&s));
    assert(pixels[0][1]==13); /* narrow peak preserved by max pool */
    assert(pixels[7][0]==13 && pixels[4][2]==13);
    assert(pixels[0][0]==0);
    flux_spectrum_t narrow={bins+2,1};
    assert(flux_widget_spectrum(&small,&ops,(flux_rect_t){0,0,8,8},&narrow));
    for(unsigned x=0;x<8;++x) assert(pixels[0][x]==13);

    /* Row order 2,0,1; stride padding must not be interpreted as data. */
    const uint8_t ring[]={16,32,255,48,64,255,240,0,255};
    flux_waterfall_t w={ring,2,3,3,2,sizeof(ring)};
    assert(flux_widget_waterfall(&small,&ops,(flux_rect_t){0,0,2,4},&w));
    assert(pixels[0][0]==15 && pixels[0][1]==0);
    assert(pixels[1][0]==1 && pixels[1][1]==2);
    assert(pixels[2][0]==3 && pixels[2][1]==4 && pixels[3][0]==0);
    unsigned saved=calls;
    w.bytes=7;
    assert(!flux_widget_waterfall(&small,&ops,(flux_rect_t){0,0,2,4},&w) && calls==saved);
    w.bytes=sizeof(ring); w.head=3;
    assert(!flux_widget_waterfall(&small,&ops,(flux_rect_t){0,0,2,4},&w) && calls==saved);
    w.head=2;

    assert(flux_widget_meter(&small,&ops,(flux_rect_t){12,14,8,8},255));
    assert(pixels[15][15]==13);
    assert(flux_widget_meter(&small,&ops,(flux_rect_t){12,14,8,8},0));
    assert(pixels[15][15]==0);

    flux_signal_layout_t l;
    assert(flux_signal_layout(&color,&l) && l.spectrum.h && l.waterfall.h);
    assert(l.spectrum.y+l.spectrum.h==l.waterfall.y);
    assert(flux_signal_layout(&mono,&l) && l.meter.h && !l.spectrum.h);
    flux_dashboard_t d={{"RX","A 1","B 2","RF","MENU",0,FLUX_UI_RX},&s,&w,128,1};
    assert(flux_dashboard_draw(&small,&ops,scaled,&d)==-17);
    assert(presents==1 && scale_calls>=1);
    assert(flux_scan_draw(&small,&ops,&d)==-17 && presents==2);
    d.spectrum=0;
    saved=calls;
    assert(flux_scan_draw(&small,&ops,&d)==-1 && calls==saved);
    assert(flux_dashboard_draw(&small,&ops,0,&d)==-17 && presents==3);
    flux_presence_entry_t heard={.hz=146520000,.heard_ms=100,.source=1,.call="AG7SU"};
    assert(flux_widget_last_heard(&small,&ops,(flux_rect_t){0,0,16,2},&heard,120));
    assert(!strcmp(last_text,"HEARD AG7SU"));
    assert(flux_widget_last_heard(&small,&ops,(flux_rect_t){0,0,16,2},&heard,100+FLUX_PRESENCE_TTL_MS));
    assert(!strcmp(last_text,"HEARD --"));
    saved=calls;
    assert(!flux_widget_last_heard(&small,&ops,(flux_rect_t){0,0,10,2},&heard,120));
    assert(calls==saved);
    return 0;
}
