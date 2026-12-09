/* Native panel adapter and receive-status reference screen. MIT */
#include "base.h"
#include "hw.h"
#include "flux_panel.h"
#include "rf_rx.h"
#include "../../../c/common/flux_scan.h"
#include "../../../c/common/flux_input.h"
#include "../../../c/common/flux_widgets.h"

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

/* Upstream keys.c owns debouncing/long-press policy. Translate its event
 * vocabulary into the same logical IDs the K6 host uses; do not rescan GPIO. */
static flux_key_event_t portable_key(key_event_t e) {
    int code=keys_surf_code(e);
    if(!code || (code&0x80))return (flux_key_event_t){FLUX_KEY_IDLE,0};
    return (flux_key_event_t){e.kind==KEV_REPEAT ? FLUX_KEY_REPEAT:FLUX_KEY_PRESS,
                              (uint8_t)code};
}

static void rx_status_draw(uint32_t hz, int dbm) {
    char freq[]="000.000 MHz";
    dec3(freq,hz/1000000u);dec3(freq+4,hz/1000u%1000u);
    char level[]="RSSI -000 dBm";
    level[5]=dbm<0?'-':'+';
    dec3(level+6,(uint32_t)(dbm<0?-dbm:dbm));
    const flux_status_view_t view={"FLUX RX STATUS",freq,level,"LIVE RSSI ESTIMATE",
                                    "EXIT: FLUX HOME",0,FLUX_UI_RX};
    (void)flux_display_status(&flux_uv21_display,&flux_uv21_panel,&view);
}

static void home_draw(unsigned selected) {
    static const char *const names[]={"RX STATUS","WATERFALL","RADIO INFO","RETURN SURF"};
    fill(0,(flux_rect_t){0,0,LCD_W,LCD_H},
         flux_display_color(&flux_uv21_display,FLUX_UI_BG));
    (void)flux_display_text(&flux_uv21_display,&flux_uv21_panel,
        (flux_rect_t){0,0,LCD_W,18},"FLUX RADIO",
        FLUX_UI_ACCENT,FLUX_UI_BG);
    for(unsigned i=0;i<4;i++) {
        const int chosen=i==selected;
        (void)flux_display_text(&flux_uv21_display,&flux_uv21_panel,
            (flux_rect_t){0,(uint16_t)(30+i*24),LCD_W,20},names[i],
            chosen ? FLUX_UI_SELECTED_TEXT:FLUX_UI_TEXT,
            chosen ? FLUX_UI_SELECTED_BG:FLUX_UI_BG);
    }
    (void)flux_display_text(&flux_uv21_display,&flux_uv21_panel,
        (flux_rect_t){0,137,LCD_W,16},"MENU: OPEN EXIT:SURF",
        FLUX_UI_MUTED,FLUX_UI_BG);
}

static void info_draw(void) {
    /* Label chip IDs as probed, not inferred from factory stickers. */
    const flux_status_view_t v={"FLUX DEVICE","AT32F421",
        "BK4829 / 4829","RGB565 128x160","EXIT: FLUX HOME",0,FLUX_UI_ACCENT};
    (void)flux_display_status(&flux_uv21_display,&flux_uv21_panel,&v);
}


/* The first receive-only shared-widget scanner on the real UV-21 driver.
 * A compact history bounds RAM usage. It never turns on the PA or speaker.
 * Input is checked BETWEEN bins, not during the synchronous RF settle. */
#define SCAN_BINS 48u
#define SCAN_ROWS 16u
static uint8_t scan_history[SCAN_BINS*SCAN_ROWS];
static uint8_t scan_bins[SCAN_BINS];

static int scan_key_exit(void) {
    keys_poll();
    key_event_t e;
    while(keys_pop(&e)) {
        surf_note_activity();
        flux_key_event_t k=portable_key(e);
        if(k.key==FLUX_KEY_EXIT && k.kind==FLUX_KEY_PRESS)return 1;
    }
    return 0;
}

static int receive_window(uint32_t hz,uint32_t *first) {
    const uint32_t span=SCAN_BINS*5000u/2u;
    static const uint32_t ranges[][2]={{108000000u,174000000u},
                                        {220000000u,260000000u},
                                        {400000000u,520000000u}};
    for(unsigned i=0;i<3;i++) {
        if(hz>=ranges[i][0]+span && hz<=ranges[i][1]-span) {
            *first=hz-span;
            return 1;
        }
    }
    return 0; /* do not scan outside measured/configured receive bands */
}

static void flux_uv21_spectrum(uint32_t hz) {
    uint32_t first;
    if(!receive_window(hz,&first)) {
        con_puts("flux scan invalid range");con_nl();
        return;
    }
    const flux_rf_t rf={0};
    flux_scan_t scan;
    char label[]="SCAN 000.000";
    dec3(label+5,hz/1000000u);dec3(label+9,hz/1000u%1000u);
    const flux_rect_t sp={0,18,LCD_W,57},wf={0,79,LCD_W,SCAN_ROWS};
    const flux_spectrum_t spectrum={scan_bins,SCAN_BINS};
    const flux_waterfall_t waterfall={scan_history,SCAN_BINS,SCAN_ROWS,SCAN_BINS,
                                     0,sizeof(scan_history)};
    for(unsigned i=0;i<sizeof scan_history;i++)scan_history[i]=0;
    fill(0,(flux_rect_t){0,0,LCD_W,LCD_H},flux_display_color(&flux_uv21_display,FLUX_UI_BG));
    (void)flux_display_text(&flux_uv21_display,&flux_uv21_panel,(flux_rect_t){0,0,LCD_W,12},
        label,FLUX_UI_ACCENT,FLUX_UI_BG);
    (void)flux_display_text(&flux_uv21_display,&flux_uv21_panel,(flux_rect_t){0,137,LCD_W,12},
        "RX ONLY / EXIT",FLUX_UI_TEXT,FLUX_UI_BG);
    con_puts("flux scan start");con_kv_hex("hz",hz,8);con_nl();
    unsigned head=0,frames=0;
    uint32_t t0=uptime_ticks();
    while((uint32_t)(uptime_ticks()-t0)<200000u) { /* max 20 s */
        if(scan_key_exit())break;
        if(!flux_scan_init(&scan,first,5000u,SCAN_BINS,3000u,FLUX_RF_WIDE))break;
        for(unsigned i=0;i<SCAN_BINS;i++) {
            surf_check_power_off();
            if(scan_key_exit())goto finished;
            int dbm;
            if(!flux_scan_step(&scan,&rf,&dbm))goto finished;
            int amplitude=(dbm+130)*3; /* bounded visual power only, not calibrated */
            scan_bins[i]=(uint8_t)(amplitude<0?0:amplitude>255?255:amplitude);
        }
        head=(head+SCAN_ROWS-1u)%SCAN_ROWS;
        for(unsigned i=0;i<SCAN_BINS;i++)
            scan_history[head*SCAN_BINS+i]=scan_bins[i];
        flux_waterfall_t w=waterfall;
        w.head=(uint16_t)head;
        (void)flux_widget_spectrum(&flux_uv21_display,&flux_uv21_panel,sp,&spectrum);
        (void)flux_widget_waterfall(&flux_uv21_display,&flux_uv21_panel,wf,&w);
        frames++;
    }
finished:
    flux_rf_tune_rx(&rf,hz,FLUX_RF_WIDE); /* SURF also restores its full state */
    con_puts("flux scan end");con_kv_dec("frames",frames);con_nl();
}

/* A bounded foreground app shell; SURF handles modules, RF monitoring and
 * power as usual when we leave. No TX, memory writes, or cross-app heap. */
void flux_uv21_home(uint32_t hz) {
    const flux_rf_t rf={0};
    unsigned selected=0,screen=0;
    uint32_t start=uptime_ticks(),last_sample=0;
    int dbm=-174;
    gpio_set(LCD_BL,1);
    home_draw(selected);
    con_puts("flux home");con_nl();
    while((uint32_t)(uptime_ticks()-start)<600000u) { /* 60 s failsafe */
        surf_check_power_off();
        keys_poll();
        key_event_t key;
        while(keys_pop(&key)) {
            surf_note_activity();
            flux_key_event_t e=portable_key(key);
            if(e.kind!=FLUX_KEY_PRESS && e.kind!=FLUX_KEY_REPEAT)continue;
            if(e.key==FLUX_KEY_EXIT) {
                if(screen==0) return;
                screen=0;home_draw(selected);
            } else if(screen==0 && (e.key==FLUX_KEY_UP || e.key==FLUX_KEY_DOWN)) {
                selected=(selected+(e.key==FLUX_KEY_UP ? 3u : 1u))%4u;
                home_draw(selected);
            } else if(screen==0 && e.key==FLUX_KEY_MENU) {
                if(selected==3)return;
                screen=selected==0 ? 1u:(selected==1 ? 3u:2u);
                if(screen==1) {
                    flux_scan_t scan;
                    if(flux_scan_init(&scan,hz,1,1,3000,FLUX_RF_WIDE) &&
                       flux_scan_step(&scan,&rf,&dbm)) {
                        rx_status_draw(hz,dbm);
                        con_puts("flux status");
                        con_kv_hex("hz",hz,8);
                        con_kv_hex("dbm",(uint32_t)dbm&0xffffu,4);
                        con_nl();
                    } else { screen=0;home_draw(selected); }
                } else if(screen==3) {
                    /* The scanner owns RF and LCD until it returns, then SURF
                     * or the home shell can safely retune/repaint. */
                    flux_uv21_spectrum(hz);
                    screen=0;home_draw(selected);
                } else {
                    info_draw();con_puts("flux device");con_nl();
                }
            }
        }
        const uint32_t now=uptime_ticks();
        if(screen==1 && (uint32_t)(now-last_sample)>=4000u) {
            last_sample=now;
            int next=flux_rf_rssi_dbm(&rf);
            if(next!=dbm) {dbm=next;rx_status_draw(hz,dbm);}
        }
        delay_ms(10);
    }
    con_puts("flux home timeout");con_nl();
}

/* Backwards-compatible callable one-shot diagnostic, now routed through
 * the home app by the host's long-0 action. */
void flux_uv21_status(uint32_t hz) {
    flux_uv21_home(hz);
}
