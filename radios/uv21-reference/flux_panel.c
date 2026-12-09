/* Native panel adapter and receive-status reference screen. MIT */
#include "base.h"
#include "hw.h"
#include "flux_panel.h"
#include "rf_rx.h"
#include "../../../c/common/flux_scan.h"
#include "../../../c/common/flux_surf_lens.h"
#include "../../../c/common/flux_surf_peaks.h"
#include "../../../c/common/flux_surf_sampling.h"
#include "../../../c/common/flux_input.h"
#include "../../../c/common/flux_widgets.h"
#include "../../../c/common/flux_theme.h"
#include "../../../c/common/flux_vfo.h"
#include "../../../c/common/flux_rx_squelch.h"

extern uint32_t surf_backlight_time; /* runtime-only, 5-second units */
/* Both VFOs live in RAM; SURF is authoritative on a return handoff. */
static flux_vfo_t station_vfo;
static uint8_t station_ready;
static const flux_vfo_range_t uv21_rx_ranges[] = {
    {108000000u,174000000u},
    {220000000u,260000000u},
    {400000000u,520000000u}
};
#define UV21_RX_N 3u

/* All receiver audio starts OFF; AUTO is RSSI-only and experimental until
 * physical noise floor and AF behavior have been calibrated. No NOR writes. */
enum { RX_AUDIO_OFF, RX_AUDIO_MON, RX_AUDIO_AUTO };
static uint8_t rx_audio_mode;
static uint8_t rx_sql_index=1u;
static const int16_t rx_sql_open_dbm[3]={-110,-100,-90};
static flux_rx_squelch_t rx_sql;

static void rx_audio_hush(void) {
    uv21_rx_monitor_set(0);
    flux_rx_squelch_reset(&rx_sql);
}
static void rx_audio_rearm(void) {
    rx_audio_hush();
    (void)flux_rx_squelch_init(&rx_sql,rx_sql_open_dbm[rx_sql_index],6u);
    if(rx_audio_mode==RX_AUDIO_MON)uv21_rx_monitor_set(1);
}
static void rx_audio_set_mode(uint8_t mode) {
    rx_audio_mode=mode<=RX_AUDIO_AUTO?mode:RX_AUDIO_OFF;
    rx_audio_rearm();
}
static void rx_audio_sample(int dbm) {
    if(rx_audio_mode!=RX_AUDIO_AUTO)return;
    int changed=flux_rx_squelch_sample(&rx_sql,dbm);
    if(changed) {
        uv21_rx_monitor_set(changed>0);
        con_puts("flux rx squelch");
        con_kv_dec("open",(uint32_t)(changed>0));
        con_kv_dec("threshold_absdbm",(uint32_t)(-rx_sql.open_dbm));
        con_nl();
    }
}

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
    /* Native Flux handles the VFO/MR key at keydown. Upstream SURF's
     * release-only mapping can lose a KEV_SINGLE after a slow SPI redraw.
     * Ignore its subsequent release/long events to avoid toggling twice.
     * SURF still uses the original driver/keymap unchanged. */
    if(e.key==K_VM)
        return e.kind==KEV_PRESS ?
            (flux_key_event_t){FLUX_KEY_PRESS,FLUX_KEY_VM} :
            (flux_key_event_t){FLUX_KEY_IDLE,0};
    int code=keys_surf_code(e);
    if(!code || (code&0x80))return (flux_key_event_t){FLUX_KEY_IDLE,0};
    return (flux_key_event_t){e.kind==KEV_REPEAT ? FLUX_KEY_REPEAT:FLUX_KEY_PRESS,
                              (uint8_t)code};
}

static void battery_label(char *label) {
    flux_rx_health_t h=flux_uv21_health();
    label[4]=h.battery_valid ? (char)('0'+h.battery_bars):'-';
}
static void home_battery(void) {
    char label[]="BAT 0/4";
    battery_label(label);
    const uint16_t fg=flux_display_color(&flux_uv21_display,FLUX_UI_SELECTED_TEXT);
    const uint16_t bg=flux_display_color(&flux_uv21_display,FLUX_UI_SELECTED_BG);
    text_draw(77,4,label,fg,bg,1);
}
static void health_log(void) {
    flux_rx_health_t h=flux_uv21_health();
    con_puts("flux health");
    con_kv_dec("adc",h.battery_raw_adc);
    con_kv_dec("bars",h.battery_bars);
    con_kv_dec("valid",h.battery_valid);
    con_kv_dec("mon",h.monitor_active);
    con_kv_dec("mode",rx_audio_mode);
    con_kv_dec("sql_absdbm",(uint32_t)(-rx_sql_open_dbm[rx_sql_index]));
    con_nl();
}

static void rx_status_draw(uint32_t hz, int dbm) {
    char freq[]="000.000 MHz";
    dec3(freq,hz/1000000u);dec3(freq+4,hz/1000u%1000u);
    char level[]="RSSI -000 dBm";
    level[5]=dbm<0?'-':'+';
    dec3(level+6,(uint32_t)(dbm<0?-dbm:dbm));
    flux_rx_health_t h=flux_uv21_health();
    char health[]="BAT -/4 ADC 0000";
    health[4]=h.battery_valid?(char)('0'+h.battery_bars):'-';
    unsigned raw=h.battery_raw_adc;
    for(unsigned i=0;i<4u;i++) {
        health[16u-i]=(char)('0'+raw%10u);raw/=10u;
    }
    const flux_status_view_t view={"FLUX RX STATUS",freq,level,health,
                                    "EXIT: FLUX HOME",0,FLUX_UI_RX};
    (void)flux_display_status(&flux_uv21_display,&flux_uv21_panel,&view);
}

static const char *audio_label(void) {
    if(rx_audio_mode==RX_AUDIO_OFF)return "RX AUDIO: OFF";
    if(rx_audio_mode==RX_AUDIO_MON)return "RX AUDIO: MON";
    static char label[]="RX AUTO: -000dBm";
    unsigned n=(unsigned)(-rx_sql_open_dbm[rx_sql_index]);
    label[10]=(char)('0'+n/100u);
    label[11]=(char)('0'+n/10u%10u);
    label[12]=(char)('0'+n%10u);
    return label;
}

static const char *light_label(void) {
    if(!surf_backlight_time)return "LIGHT: ALWAYS";
    if(surf_backlight_time==6u)return "LIGHT: 30 SEC";
    if(surf_backlight_time==24u)return "LIGHT: 120 SEC";
    return "LIGHT: 60 SEC";
}

static void home_signal(int dbm) {
    const uint16_t bg=flux_display_color(&flux_uv21_display,FLUX_UI_BG);
    const uint16_t fg=flux_display_color(&flux_uv21_display,FLUX_UI_TEXT);
    char label[]="RSSI -000 dBm";
    label[5]=dbm<0?'-':'+';
    dec3(label+6,(uint32_t)(dbm<0?-dbm:dbm));
    fill(0,(flux_rect_t){0,57,LCD_W,22},bg);
    text_draw(7,57,label,fg,bg,1);
    /* Relative on-screen strength, not a calibrated S-unit reading. */
    int n=(dbm+130)*3;
    uint8_t level=(uint8_t)(n<0?0:n>255?255:n);
    (void)flux_widget_meter(&flux_uv21_display,&flux_uv21_panel,
                            (flux_rect_t){7,71,LCD_W-14,5},level);
}

/* Frequency edits and VFO switching must not repaint a 128x160 LCD:
 * keep GPIO/keypad release latency short, independent of menu redraw. */
static void home_vfo_draw(const flux_vfo_t *vfo) {
    const uint16_t bg=flux_display_color(&flux_uv21_display,FLUX_UI_BG);
    const uint16_t fg=flux_display_color(&flux_uv21_display,FLUX_UI_TEXT);
    const uint16_t accent=flux_display_color(&flux_uv21_display,FLUX_UI_ACCENT);
    const uint16_t dim=flux_display_color(&flux_uv21_display,FLUX_UI_MUTED);
    fill(0,(flux_rect_t){0,20,LCD_W,37},bg);
    const uint32_t hz=flux_vfo_current(vfo);
    char freq[]="000.000";
    dec3(freq,hz/1000000u);dec3(freq+4,hz/1000u%1000u);
    if(vfo->edit_len) {
        for(unsigned i=0;i<6u;i++)
            freq[i+(i>=3u)]=i<vfo->edit_len?vfo->edit[i]:'_';
    }
    text_draw(8,26,freq,fg,bg,2);
    text_draw(84,34,"MHz",accent,bg,1);
    char label[]="VFO A / 05K MENU";
    label[4]=vfo->active?'B':'A';
    const uint32_t step=flux_vfo_step_hz(vfo)/1000u;
    label[8]=(char)('0'+step/10u);
    label[9]=(char)('0'+step%10u);
    if(vfo->tuning) {
        label[12]='T';label[13]='U';label[14]='N';label[15]='E';
    }
    text_draw(8,48,label,dim,bg,0);
}

static void home_draw(const flux_vfo_t *vfo,int dbm,unsigned selected) {
    static const char *const names[]={
        "RX STATUS","WATERFALL","DEVICE INFO","ENTER SURF",0,0,0
    };
    char theme_label[21]="THEME: ";
    const char *theme=flux_theme_name(flux_theme_current());
    unsigned k=7;
    while(theme && *theme && k<sizeof(theme_label)-1u)theme_label[k++]=*theme++;
    theme_label[k]=0;
    const uint16_t bg=flux_display_color(&flux_uv21_display,FLUX_UI_BG);
    const uint16_t fg=flux_display_color(&flux_uv21_display,FLUX_UI_TEXT);
    const uint16_t bar=flux_display_color(&flux_uv21_display,FLUX_UI_SELECTED_BG);
    const uint16_t selected_fg=flux_display_color(&flux_uv21_display,FLUX_UI_SELECTED_TEXT);
    const uint16_t dim=flux_display_color(&flux_uv21_display,FLUX_UI_MUTED);
    fill(0,(flux_rect_t){0,0,LCD_W,LCD_H},bg);
    fill(0,(flux_rect_t){0,0,LCD_W,18},bar);
    text_draw(6,4,"FLUX",selected_fg,bar,1);
    /* Three compact signal bars echo the Flux mark. */
    fill(0,(flux_rect_t){39,11,3,4},selected_fg);
    fill(0,(flux_rect_t){45,7,3,8},selected_fg);
    fill(0,(flux_rect_t){51,3,3,12},selected_fg);
    home_battery();
    home_vfo_draw(vfo);
    home_signal(dbm);
    for(unsigned i=0;i<7;i++) {
        const int chosen=i==selected;
        const uint16_t rowbg=chosen ? bar:bg;
        const uint16_t rowfg=chosen ? selected_fg:fg;
        const unsigned y=79u+i*10u;
        fill(0,(flux_rect_t){3,(uint16_t)y,LCD_W-6,10},rowbg);
        const char *title=i==4 ? audio_label() :
                          i==5 ? theme_label : i==6 ? light_label():names[i];
        text_draw(9,y,title,rowfg,rowbg,1);
    }
    text_draw(4,150,vfo->edit_len ? "MENU SAVE # DEL X CANCEL" :
              rx_audio_mode==RX_AUDIO_AUTO ? "AUTO: # SQL * STEP" :
              "V MODE * STEP W A/B",dim,bg,0);
}

static void info_draw(void) {
    /* Label chip IDs as probed, not inferred from factory stickers. */
    const flux_status_view_t v={"FLUX DEVICE","AT32F421",
        "BK4829 / 4829","RGB565 128x160","EXIT: FLUX HOME",0,FLUX_UI_ACCENT};
    (void)flux_display_status(&flux_uv21_display,&flux_uv21_panel,&v);
}


/* Temporary receive-only diagnostic: K6 lens and shared peak-policy state.
 * This still lacks the complete K6 SURF application, interactive peak jump,
 * repeater overlays and SURF-IQ. The RF service is owned by this one
 * foreground session and must never transmit. */
#define SCAN_BINS FLUX_SURF_LENS_BINS
#define SCAN_ROWS 12u
static uint8_t scan_history[SCAN_BINS*SCAN_ROWS];
static uint8_t scan_bins[SCAN_BINS];
/* Raw, encoded previous-sweep RSSI is separate from the display-scaled
 * spectrum. Needed for K6's immediate rising-bin confirmation policy. */
static uint8_t scan_prior[SCAN_BINS];
/* 250-Hz deltas exactly represent the lens's 500-Hz bin centers and
 * half-bin/20-kHz sub-sample positions, even at the outer 5-MHz span.
 * Saves 126 B SRAM over full frequencies on the UV-21's 16-KiB RAM. */
#define SCAN_BEST_UNIT_HZ 250
static int16_t scan_best_delta[SCAN_BINS];
#define SCAN_QUICK_MATCH_HZ 30000u  /* uncertain center in a 24-kHz-wide RF passband */
#define SCAN_PEAK_SLOTS 8u
static flux_surf_peak_t scan_peaks[SCAN_PEAK_SLOTS];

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

static int receive_window(uint32_t hz,uint32_t span,
                          uint32_t *lo,uint32_t *hi) {
    /* Require the whole lens to stay in a validated radio receive band. */
    if(!span || !lo || !hi)return 0;
    for(unsigned i=0;i<UV21_RX_N;i++) {
        uint32_t low=uv21_rx_ranges[i].lo,high=uv21_rx_ranges[i].hi;
        if(hz>=low && hz<=high && hz-low>=span && high-hz>=span) {
            *lo=low;*hi=high;
            return 1;
        }
    }
    return 0;
}

static void flux_uv21_spectrum(uint32_t hz) {
    uint16_t offsets[FLUX_SURF_LENS_HALF_BINS+1u];
    if(!flux_surf_lens_offsets(offsets,0u))return;
    uint32_t lo,hi;
    if(!receive_window(hz,(uint32_t)offsets[FLUX_SURF_LENS_HALF_BINS]*
                         FLUX_SURF_LENS_UNIT_HZ,&lo,&hi)) {
        con_puts("flux scan invalid range");con_nl();
        return;
    }
    const flux_rf_t rf={0};
    /* Shared candidate/floor/caret policy with bounded immediate probes.
     * Fine-bin sub-sampling and peak-jump selection are still pending. */
    uint8_t scratch[SCAN_BINS];
    for(unsigned i=0;i<SCAN_PEAK_SLOTS;i++)scan_peaks[i].h=0;
    for(unsigned i=0;i<SCAN_BINS;i++)scan_prior[i]=0;
    char label[]="LENS 000.000";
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
        "K6 LENS / EXIT",FLUX_UI_TEXT,FLUX_UI_BG);
    con_puts("flux scan start");con_kv_hex("hz",hz,8);con_nl();
    unsigned head=0,frames=0,prior_floor=0;
    uint32_t t0=uptime_ticks(),last_decay=t0,last_refine_hint=0;
    while((uint32_t)(uptime_ticks()-t0)<200000u) { /* max 20 s */
        if(scan_key_exit())break;
        unsigned quick_budget=FLUX_SURF_PEAK_CONFIRM_LIMIT,immediate=0;
        for(unsigned i=0;i<SCAN_BINS;i++) {
            surf_check_power_off();
            if(scan_key_exit())goto finished;
            uint32_t sample_hz=flux_surf_lens_frequency(hz,offsets,i,lo,hi);
            if(!sample_hz) {scan_bins[i]=0;scan_best_delta[i]=0;continue;}
            uint32_t cov_lo=sample_hz,cov_hi=sample_hz;
            (void)flux_surf_sample_coverage(hz,offsets,i,lo,hi,
                                            &cov_lo,&cov_hi);
            flux_surf_sample_plan_t plan=flux_surf_sample_plan(
                cov_lo,cov_hi,sample_hz,FLUX_SURF_SUBSAMPLE_HZ);
            int dbm=-999,heard=0,fast_done=0;
            uint32_t best_hz=sample_hz,read_hz;
            /* Exactly one read in the current narrow lens. Other supported
             * spans automatically gain K6's 20-kHz spaced reads. Receiver
             * ownership and key/power cancellation stay with this adapter. */
            while((read_hz=flux_surf_sample_next(&plan))!=0) {
                surf_check_power_off();
                if(scan_key_exit())goto finished;
                if(read_hz<lo || read_hz>hi)continue;
                flux_rf_tune_rx(&rf,read_hz,FLUX_RF_WIDE);
                flux_rf_wait_us(&rf,3000u);
                int observed=flux_rf_rssi_dbm(&rf);
                if(heard && observed<=dbm)continue;
                heard=1;dbm=observed;best_hz=read_hz;
                /* Same rising-bin gate and four-probe budget as K6.
                 * Confirm on the strongest actual sub-read, not a possibly
                 * distant bin center, before a pulsed signal unkeys. */
                if(!fast_done && frames && prior_floor && quick_budget &&
                   flux_surf_peak_confirm_rise(dbm,scan_prior[i],
                       (int)prior_floor,1,(int)quick_budget,0,
                       flux_surf_peak_good(scan_peaks,SCAN_PEAK_SLOTS,
                                           best_hz,SCAN_QUICK_MATCH_HZ))) {
                    fast_done=1;quick_budget--;
                    flux_rf_wait_us(&rf,9000u);
                    int settled=flux_rf_rssi_dbm(&rf);
                    int encoded=settled+174;
                    if(encoded<1)encoded=1;
                    if(encoded>255)encoded=255;
                    flux_surf_offer_t fast=flux_surf_peak_offer(
                        scan_peaks,SCAN_PEAK_SLOTS,best_hz,60u,
                        SCAN_QUICK_MATCH_HZ,(uint8_t)encoded,
                        (int)prior_floor-174,6u,0);
                    if(fast.committed && flux_surf_peak_good(scan_peaks,
                            SCAN_PEAK_SLOTS,best_hz,SCAN_QUICK_MATCH_HZ))
                        immediate++;
                }
            }
            /* An edge-only coverage can contain no valid sampled frequency:
             * K6 falls back to the nominal bin center in this case. */
            if(!heard) {
                flux_rf_tune_rx(&rf,sample_hz,FLUX_RF_WIDE);
                flux_rf_wait_us(&rf,3000u);
                dbm=flux_rf_rssi_dbm(&rf);
            }
            scan_best_delta[i]=(int16_t)(((int32_t)best_hz-(int32_t)hz)/
                                            SCAN_BEST_UNIT_HZ);
            int level=dbm+174;  /* same 0=unknown encoding as K6 SURF */
            scan_bins[i]=(uint8_t)(level<1?1:level>255?255:level);
        }
        unsigned floor=flux_surf_floor_quartile(scan_bins,scratch,SCAN_BINS,0u);
        /* K6's shared refinement decision, as a diagnostic only. It does
         * not retune, open the speaker, or claim interactive SURF parity. */
        unsigned refine_a,refine_z;
        uint32_t refine_hint=0;
        if(flux_surf_peak_refine_bins(scan_bins,offsets,SCAN_BINS,
                                      FLUX_SURF_LENS_HALF_BINS,8u,hz,lo,hi,
                                      20000u,&refine_a,&refine_z)) {
            uint32_t left=(uint32_t)((int32_t)hz+
                (int32_t)scan_best_delta[refine_a]*SCAN_BEST_UNIT_HZ);
            uint32_t right=(uint32_t)((int32_t)hz+
                (int32_t)scan_best_delta[refine_z]*SCAN_BEST_UNIT_HZ);
            refine_hint=(left+right)>>1;
        }
        /* Repeat a stable hint every fourth frame: an initial console
         * transition can consume the first line, and a serial client may
         * attach partway through a sweep. No RF retune is implied. */
        if(refine_hint && refine_hint!=hz &&
           (refine_hint!=last_refine_hint || !(frames & 3u))) {
            con_puts("flux scan refine");
            con_kv_hex("candidate_hz",refine_hint,8);
            con_nl();
        }
        last_refine_hint=refine_hint;
        for(unsigned i=0;i<SCAN_BINS;i++)scan_prior[i]=scan_bins[i];
        prior_floor=floor;
        int floor_dbm=(int)floor-174;
        unsigned probes=0,confirmed=0;
        for(unsigned i=0;i<SCAN_BINS && probes<quick_budget;i++) {
            if(!flux_surf_is_peak(scan_bins,SCAN_BINS,i,floor))continue;
            unsigned a,z;
            flux_surf_peak_plateau(scan_bins,SCAN_BINS,i,
                                   FLUX_SURF_LENS_HALF_BINS,8u,&a,&z);
            /* Coarse bins must carry the strongest actual RF read into
             * shared peak confirmation, not the logarithmic bin center. */
            uint32_t left=(uint32_t)((int32_t)hz+
                (int32_t)scan_best_delta[a]*SCAN_BEST_UNIT_HZ);
            uint32_t right=(uint32_t)((int32_t)hz+
                (int32_t)scan_best_delta[z]*SCAN_BEST_UNIT_HZ);
            if(!left || !right)continue;
            uint32_t center=(left+right)>>1;
            if(flux_surf_peak_good(scan_peaks,SCAN_PEAK_SLOTS,
                                   center,5000u)) {confirmed++;continue;}
            /* Only use unspent per-sweep probes for unconfirmed peaks. */
            probes++;
            flux_rf_tune_rx(&rf,center,FLUX_RF_WIDE);
            flux_rf_wait_us(&rf,12000u);
            int settled=flux_rf_rssi_dbm(&rf);
            int encoded=settled+174;
            if(encoded<1)encoded=1;
            if(encoded>255)encoded=255;
            flux_surf_offer_t offered=flux_surf_peak_offer(
                scan_peaks,SCAN_PEAK_SLOTS,center,10u,5000u,
                (uint8_t)encoded,floor_dbm,6u,0);
            if(offered.committed &&
               flux_surf_peak_good(scan_peaks,SCAN_PEAK_SLOTS,center,5000u))
                confirmed++;
        }
        const uint32_t now=uptime_ticks();
        uint32_t elapsed=(now-last_decay)/1000u; /* 100 ms/caret unit */
        if(elapsed) {
            last_decay+=elapsed*1000u;
            flux_surf_peak_decay(scan_peaks,SCAN_PEAK_SLOTS,elapsed);
        }
        /* Only now convert the K6 RSSI levels to normalized display ink.
         * K6 and UV-21 peak qualification both use the *unscaled* samples. */
        for(unsigned i=0;i<SCAN_BINS;i++) {
            int dbm=(int)scan_bins[i]-174;
            int amplitude=(dbm+130)*3;
            scan_bins[i]=(uint8_t)(amplitude<0?0:amplitude>255?255:amplitude);
        }
        head=(head+SCAN_ROWS-1u)%SCAN_ROWS;
        for(unsigned i=0;i<SCAN_BINS;i++)
            scan_history[head*SCAN_BINS+i]=scan_bins[i];
        flux_waterfall_t w=waterfall;
        w.head=(uint16_t)head;
        (void)flux_widget_spectrum(&flux_uv21_display,&flux_uv21_panel,sp,&spectrum);
        (void)flux_widget_waterfall(&flux_uv21_display,&flux_uv21_panel,wf,&w);
        const uint16_t accent=flux_display_color(&flux_uv21_display,FLUX_UI_ACCENT);
        const uint16_t bg=flux_display_color(&flux_uv21_display,FLUX_UI_BG);
        fill(0,(flux_rect_t){0,94,LCD_W,36},bg);
        unsigned remembered=0;
        for(unsigned k=0;k<SCAN_PEAK_SLOTS;k++) {
            const flux_surf_peak_t *p=&scan_peaks[k];
            if(!p->h || p->bad)continue;
            uint32_t best_delta=UINT32_MAX;
            unsigned best=SCAN_BINS;
            for(unsigned i=0;i<SCAN_BINS;i++) {
                uint32_t f=flux_surf_lens_frequency(hz,offsets,i,lo,hi);
                if(!f)continue;
                uint32_t delta=f>p->f?f-p->f:p->f-f;
                if(delta<best_delta) {best_delta=delta;best=i;}
            }
            if(best<SCAN_BINS) {
                fill(0,(flux_rect_t){(uint16_t)(best*2u),96,3,5},accent);
                remembered++;
            }
        }
        char state[]="CONF 0  LIVE 0";
        state[5]=(char)('0'+confirmed);
        state[13]=(char)('0'+remembered);
        (void)flux_display_text(&flux_uv21_display,&flux_uv21_panel,
            (flux_rect_t){0,108,LCD_W,12},state,FLUX_UI_TEXT,FLUX_UI_BG);
        con_puts("flux scan peaks");
        con_kv_dec("floor_absdbm",(uint32_t)(-floor_dbm));
        con_kv_dec("confirmed",confirmed);
        con_kv_dec("remembered",remembered);
        con_kv_dec("immediate",immediate);
        con_nl();
        frames++;
    }
finished:
    flux_rf_tune_rx(&rf,hz,FLUX_RF_WIDE); /* SURF also restores its full state */
    con_puts("flux scan end");con_kv_dec("frames",frames);con_nl();
}

/* A bounded foreground app shell; SURF handles modules, RF monitoring and
 * power as usual when we leave. No TX, memory writes, or cross-app heap. */
uint32_t flux_uv21_home(uint32_t hz) {
    if(!station_ready) {
        flux_vfo_init(&station_vfo,hz,146520000u);
        station_ready=1u;
    } else {
        (void)flux_vfo_adopt(&station_vfo,hz,uv21_rx_ranges,UV21_RX_N);
    }
    hz=flux_vfo_current(&station_vfo);
    const flux_rf_t rf={0};
    unsigned selected=0,screen=0;
    uint32_t last_sample=uptime_ticks(),light_at=last_sample;
    uint32_t last_theme_generation=flux_theme_generation();
    /* The Flux foreground session always starts muted. */
    rx_audio_set_mode(RX_AUDIO_OFF);
    flux_rf_tune_rx(&rf,hz,FLUX_RF_WIDE);
    int dbm=flux_rf_rssi_dbm(&rf);
    gpio_set(LCD_BL,1);
    surf_note_activity();
    home_draw(&station_vfo,dbm,selected);
    con_puts("flux home");con_nl();
    health_log();
    uint32_t last_health=uptime_ticks();
    for(;;) { /* explicit EXIT/SURF; power switch still honored */
        surf_check_power_off();
        /* A serial U2M request needs the shared SURF module arena. Return
         * control to its existing upload/session dispatcher without losing
         * the request; the browser emulator and cable use the same path. */
        if(umod_service()) {
            rx_audio_set_mode(RX_AUDIO_OFF);
            return hz;
        }
        /* Complete Designer UART palettes take effect on the radio without
         * an extra key press. Redraw from the foreground (never ISR/USART),
         * at most once per accepted palette update. */
        if(last_theme_generation!=flux_theme_generation()) {
            last_theme_generation=flux_theme_generation();
            if(screen==0)home_draw(&station_vfo,dbm,selected);
            else if(screen==1)rx_status_draw(hz,dbm);
            else if(screen==2)info_draw();
        }
        keys_poll();
        key_event_t key;
        while(keys_pop(&key)) {
            surf_note_activity();
            light_at=uptime_ticks();
            gpio_set(LCD_BL,1);
            flux_key_event_t e=portable_key(key);
            if(e.kind!=FLUX_KEY_PRESS && e.kind!=FLUX_KEY_REPEAT)continue;
            if(screen==0) {
                const unsigned a=flux_vfo_key(&station_vfo,e,uv21_rx_ranges,UV21_RX_N);
                if(a&FLUX_VFO_REJECTED) {
                    con_puts("flux vfo rejected");con_nl();
                }
                if(a&FLUX_VFO_RETUNE) {
                    hz=flux_vfo_current(&station_vfo);
                    rx_audio_hush(); /* no stale open squelch on another VFO */
                    flux_rf_tune_rx(&rf,hz,FLUX_RF_WIDE);
                    if(rx_audio_mode==RX_AUDIO_MON)uv21_rx_monitor_set(1);
                    dbm=flux_rf_rssi_dbm(&rf);
                    last_sample=uptime_ticks();
                    con_puts("flux vfo");
                    con_kv_dec("slot",station_vfo.active);
                    con_kv_hex("hz",hz,8);
                    con_nl();
                }
                if(a&FLUX_VFO_REDRAW) {
                    home_vfo_draw(&station_vfo);
                    if(a&FLUX_VFO_RETUNE)home_signal(dbm);
                }
                if(a && !(a&FLUX_VFO_MENU))continue;
                if(e.key=='#' && rx_audio_mode==RX_AUDIO_AUTO) {
                    /* Keypad '#' in AUTO cycles experimental thresholds.
                     * Frequency entry captures '#' above for backspace. */
                    rx_sql_index=(uint8_t)((rx_sql_index+1u)%3u);
                    rx_audio_rearm();
                    home_draw(&station_vfo,dbm,selected);
                    con_puts("flux squelch");
                    con_kv_dec("threshold_absdbm",(uint32_t)(-rx_sql_open_dbm[rx_sql_index]));
                    con_nl();
                    continue;
                }
            }
            if(e.key==FLUX_KEY_EXIT) {
                if(screen==0) {
                    rx_audio_set_mode(RX_AUDIO_OFF);
                    return hz;
                }
                screen=0;home_draw(&station_vfo,dbm,selected);
            } else if(screen==0 && (e.key==FLUX_KEY_UP || e.key==FLUX_KEY_DOWN)) {
                if(station_vfo.tuning)continue;
                selected=(selected+(e.key==FLUX_KEY_UP ? 6u : 1u))%7u;
                home_draw(&station_vfo,dbm,selected);
            } else if(screen==0 && e.key==FLUX_KEY_MENU) {
                if(selected==3) {
                    rx_audio_set_mode(RX_AUDIO_OFF);
                    return hz;
                }
                if(selected==4) {
                    rx_audio_set_mode((uint8_t)((rx_audio_mode+1u)%3u));
                    home_draw(&station_vfo,dbm,selected);
                    con_puts("flux rx audio");
                    con_kv_dec("monitor",(uint32_t)uv21_rx_monitor_enabled());
                    con_kv_dec("mode",rx_audio_mode);
                    con_nl();
                    continue;
                }
                if(selected==5) {
                    (void)flux_theme_select(flux_theme_custom_active()?0u:
                        (flux_theme_current()+1u)%FLUX_THEME_COUNT);
                    home_draw(&station_vfo,dbm,selected);
                    con_puts("flux theme");
                    con_kv_dec("id",flux_theme_current());
                    con_nl();
                    continue;
                }
                if(selected==6) {
                    surf_backlight_time=surf_backlight_time==12u?0u:
                        surf_backlight_time==0u?6u:
                        surf_backlight_time==6u?24u:12u;
                    surf_note_activity();
                    gpio_set(LCD_BL,1);
                    home_draw(&station_vfo,dbm,selected);
                    con_puts("flux backlight");
                    con_kv_dec("seconds",surf_backlight_time*5u);
                    con_nl();
                    continue;
                }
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
                    } else { screen=0;home_draw(&station_vfo,dbm,selected); }
                } else if(screen==3) {
                    /* The scanner owns RF and LCD until it returns, then SURF
                     * or the home shell can safely retune/repaint. */
                    rx_audio_hush();
                    flux_uv21_spectrum(hz);
                    rx_audio_rearm();
                    screen=0;home_draw(&station_vfo,dbm,selected);
                } else {
                    info_draw();con_puts("flux device");con_nl();
                }
            }
        }
        const uint32_t now=uptime_ticks();
        if((uint32_t)(now-last_health)>=30000u) {
            last_health=now;
            if(screen==0)home_battery();
            health_log();
        }
        if(screen==1 && (uint32_t)(now-last_sample)>=4000u) {
            last_sample=now;
            int next=flux_rf_rssi_dbm(&rf);
            rx_audio_sample(next);
            if(next!=dbm) {dbm=next;rx_status_draw(hz,dbm);}
        }
        if(screen==0 && (uint32_t)(now-last_sample)>=3000u) {
            last_sample=now;
            int next=flux_rf_rssi_dbm(&rf);
            rx_audio_sample(next);
            if(next!=dbm) {dbm=next;home_signal(dbm);}
        }
        if(screen==2 && (uint32_t)(now-last_sample)>=3000u) {
            last_sample=now;
            rx_audio_sample(flux_rf_rssi_dbm(&rf));
        }
        /* The Flux foreground screen obeys the same configurable inactivity
         * timer as SURF. Never modify the factory SPI settings record. */
        if(surf_backlight_time && (uint32_t)(now-light_at)>=
           surf_backlight_time*50000u)gpio_set(LCD_BL,0);
        delay_ms(10);
    }
}

/* Backwards-compatible callable one-shot diagnostic, now routed through
 * the home app by the host's long-0 action. */
void flux_uv21_status(uint32_t hz) {
    (void)flux_uv21_home(hz);
}
