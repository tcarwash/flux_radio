/* Native panel adapter and receive-status reference screen. MIT */
#include "base.h"
#include "hw.h"
#include "flux_panel.h"
#include "rf_rx.h"
#include "../../../c/common/flux_scan.h"

const flux_display_caps_t flux_uv21_display={LCD_W,LCD_H,FLUX_PIXEL_RGB565,6,10};
static void fill(void *ctx,flux_rect_t r,uint16_t color) {
    (void)ctx;
    if(flux_display_clip(&flux_uv21_display,&r))
        panel_fill(r.x,r.y,r.w,r.h,color);
}
static void text(void *ctx,flux_rect_t r,const char *s,uint16_t fg,uint16_t bg) {
    (void)ctx;
    if(!s || !flux_display_clip(&flux_uv21_display,&r))return;
    panel_fill(r.x,r.y,r.w,r.h,bg);
    /* Native font 1 has six by ten cells. Draw only whole cells in the
     * rectangle, never rely on panel-edge clipping for a subregion. */
    if(r.h<10)return;
    char line[LCD_W/6+1];
    unsigned n=0,limit=r.w/6;
    while(n<limit && s[n]) {line[n]=s[n];++n;}
    line[n]=0;
    if(n)text_draw(r.x,r.y+(r.h-10)/2,line,fg,bg,1);
}
static int present(void *ctx) {(void)ctx;return 0;} /* immediate, no flush */
const flux_display_ops_t flux_uv21_panel={0,fill,text,present};

static void dec3(char *p,uint32_t v) {
    p[0]='0'+v/100%10;p[1]='0'+v/10%10;p[2]='0'+v%10;
}
void flux_uv21_status(uint32_t hz) {
    /* SURF has yielded its receiver and screen; use its already validated
     * centre. No new frequency range or transmitter capability is implied. */
    const flux_rf_t rf={0};
    flux_scan_t scan;
    int dbm;
    if(!flux_scan_init(&scan,hz,1,1,3000,FLUX_RF_WIDE) ||
       !flux_scan_step(&scan,&rf,&dbm))return;
    char freq[]="000.000 MHz";
    dec3(freq,hz/1000000u);dec3(freq+4,hz/1000u%1000u);
    char level[]="RSSI -000 dBm";
    level[5]=dbm<0?'-':'+';
    dec3(level+6,(uint32_t)(dbm<0?-dbm:dbm));
    flux_status_view_t view={"FLUX RX STATUS",freq,level,"ESTIMATED LEVEL","EXIT: SURF",0,FLUX_UI_RX};
    if(flux_display_status(&flux_uv21_display,&flux_uv21_panel,&view))return;
    gpio_set(LCD_BL,1);
    con_puts("flux status");
    con_kv_hex("hz",hz,8);
    con_kv_hex("dbm",(uint32_t)dbm&0xffff,4);
    con_nl();
    /* Bounded foreground screen. SURF reacquires and retunes on return. */
    uint32_t start=uptime_ticks();
    while((uint32_t)(uptime_ticks()-start)<60000u) {
        surf_check_power_off();
        keys_poll();
        key_event_t e;
        while(keys_pop(&e)) {
            surf_note_activity();
            if(e.key==K_EXIT && (e.kind==KEV_SINGLE || e.kind==KEV_LONG))return;
        }
        delay_ms(10);
    }
}
