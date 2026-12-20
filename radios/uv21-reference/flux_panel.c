/* Native panel adapter and receive-status reference screen. MIT */
#include "base.h"
#include "hw.h"
#include "flux_panel.h"
#include "rf_rx.h"
#include "wdt.h"
#include "../../../c/common/flux_scan.h"
#include "../../../c/common/flux_surf_lens.h"
#include "../../../c/common/flux_surf_peaks.h"
#include "../../../c/common/flux_surf_sampling.h"
#include "../../../c/common/flux_explore_observe.h"
#include "../../../c/common/flux_explore_bands.h"
#include "../../../c/common/flux_smart_scan.h"
#include "../../../c/common/flux_priority_memories.h"
#include "../../../c/common/flux_input.h"
#include "../../../c/common/flux_app_nav.h"
#include "../../../c/common/flux_launcher.h"
#include "../../../c/common/flux_module_browser.h"
#include "../../../c/common/flux_settings_menu.h"
#include "../../../c/common/flux_widgets.h"
#include "../../../c/common/flux_dashboard_bindings.h"
#include "../../../c/common/flux_theme.h"
#include "../../../c/common/flux_vfo.h"
#include "../../../c/common/flux_standby_view.h"
#include "../../../c/common/flux_rx_memories.h"
#include "../../../c/common/flux_station_snapshot.h"
#include "../../../c/common/flux_rx_squelch.h"

extern uint32_t surf_backlight_time; /* runtime-only, 5-second units */
/* Both VFOs live in RAM; SURF is authoritative on a return handoff. */
static flux_vfo_t station_vfo;
static uint8_t station_ready;
uint8_t flux_ui_foreground,flux_ui_snapshot;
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

/* Keep one decimal formatter: full LTO otherwise duplicates the
 * division/remainder sequences at many UI callsites (1328 B measured). */
static __attribute__((noinline)) void dec3(char *p,uint32_t v) {
    p[0]='0'+v/100%10;p[1]='0'+v/10%10;p[2]='0'+v%10;
}

/* Upstream keys.c owns debouncing/long-press policy. Translate its event
 * vocabulary into the same logical IDs the K6 host uses; do not rescan GPIO. */
static flux_key_event_t portable_key(key_event_t e) {
    /* Flux foreground owns its key actions on physical key-down. The
     * upstream SURF policy emits most keys only on KEV_SINGLE (release),
     * which can be lost while the RGB565 screen is being repainted. Keep
     * the upstream key identity map but synthesize its SINGLE translation
     * from the first stable PRESS; ignore releases/longs to avoid double
     * commands. Only UP/DOWN repeat. Native SURF is unchanged. */
    const int repeat=e.kind==KEV_REPEAT;
    if(e.kind!=KEV_PRESS && !(repeat && (e.key==K_UP||e.key==K_DOWN)))
        return (flux_key_event_t){FLUX_KEY_IDLE,0};
    /* SURF explicitly maps UP/DOWN on key-down/repeat, unlike the
     * other buttons mapped on SINGLE. Preserve that mapping contract. */
    const int ud=e.key==K_UP||e.key==K_DOWN;
    int code=keys_surf_code((key_event_t){e.key,ud?e.kind:KEV_SINGLE});
    return code ? (flux_key_event_t){repeat?FLUX_KEY_REPEAT:FLUX_KEY_PRESS,
                                      (uint8_t)code} :
                  (flux_key_event_t){FLUX_KEY_IDLE,0};
}

/* Match the K6 status-bar battery silhouette; no guessed charge percent. */
static void home_battery(void) {
    flux_rx_health_t h=flux_uv21_health();
    const uint16_t fg=flux_display_color(&flux_uv21_display,FLUX_UI_SELECTED_TEXT);
    const uint16_t bg=flux_display_color(&flux_uv21_display,FLUX_UI_SELECTED_BG);
    panel_fill(99,4,26,10,bg);
    panel_fill(99,4,23,10,fg);
    panel_fill(100,5,21,8,bg);
    panel_fill(122,7,3,4,fg);
    if(h.battery_valid) {
        for(unsigned i=0;i<h.battery_bars&&i<4u;i++)
            panel_fill(102+i*5u,7,4,4,fg);
    } else text_draw(106,6,"?",fg,bg,0);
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
    flux_uart_health();
    con_nl();
}

static __attribute__((noinline)) void rx_status_draw(uint32_t hz, int dbm) {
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

/* K6 standby hierarchy: status / VFO A / signal / VFO B. The portrait
 * adapter uses the native 10x20 numeric font rather than resampling mono
 * pixels. The relative meter is deliberately NOT labeled in S units. */
static void home_signal(int dbm) {
    const uint16_t bg=flux_display_color(&flux_uv21_display,FLUX_UI_BG);
    const uint16_t fg=flux_display_color(&flux_uv21_display,FLUX_UI_TEXT);
    const uint16_t accent=flux_display_color(&flux_uv21_display,FLUX_UI_ACCENT);
    char label[]="-000dBm";
    label[0]=dbm<0?'-':'+';
    dec3(label+1,(uint32_t)(dbm<0?-dbm:dbm));
    panel_fill(0,57,LCD_W,17,bg);
    text_draw(3,61,label,fg,bg,1);
    int n=(dbm+130)/7;
    for(int i=0;i<11&&i<n;i++){
        unsigned h=(unsigned)(i<6?i+2:8);
        panel_fill(54+i*6,70-h,4,h,accent);
    }
}
/* Layout lives separately from color; a palette-only UART update does
 * not move live widgets. Selecting a stored legacy FPA1 restores defaults. */
static flux_theme_layout_t home_layout={3,{56,56},{2,2},{0}};
static uint8_t widget_pane_mode=0;
static int widget_last_dbm=-120;
static uint8_t uv21_inbox_unread=0;
static uint8_t uv21_inbox_count=0;
static uint8_t uv21_inbox_sel=0;
static uint8_t uv21_inbox_view=0;
static uint8_t uv21_inbox_read_mask=0;
static char uv21_inbox_items[4][24];

static __attribute__((noinline,unused)) void uv21_inbox_push(const char *msg){
    if(uv21_inbox_count<4u){
        unsigned idx=uv21_inbox_count++;
        unsigned j=0;
        while(msg[j]&&j<23u){uv21_inbox_items[idx][j]=msg[j];j++;}
        uv21_inbox_items[idx][j]=0;
        uv21_inbox_read_mask&=~(uint8_t)(1u<<idx);
    }
    unsigned u=0;
    for(unsigned i=0;i<uv21_inbox_count;i++)if(!(uv21_inbox_read_mask&(1u<<i)))u++;
    uv21_inbox_unread=(uint8_t)u;
}
static uint8_t uv21_mem_group=0;
static uint8_t uv21_mem_group_count=6;
static uint8_t uv21_mem_has_k6cg=0;
static char uv21_mem_group_name[13]="ALL";

static void uv21_mem_group_select(uint8_t idx){
    static const char *const defaults[6]={"ALL","FAV","RPTR","SMPX","2M","70CM"};
    if(idx>=uv21_mem_group_count)idx=0;
    uv21_mem_group=idx;
    if(idx==0u||!uv21_mem_has_k6cg){
        const char *s=defaults[idx<6u?idx:0u];
        unsigned j=0;
        while(s[j]&&j<12u){uv21_mem_group_name[j]=s[j];j++;}
        uv21_mem_group_name[j]=0;
        return;
    }
    flux_uv21_object_t grp_obj;
    uint8_t b[12];
    if(flux_uv21_object_find(&grp_obj,"K6CG")==1&&!flux_uv21_object_read(&grp_obj,12u+(unsigned)(idx-1u)*12u,b,12u)){
        unsigned j=0;
        while(j<12u&&b[j]>=0x20u&&b[j]<0x7fu){uv21_mem_group_name[j]=(char)b[j];j++;}
        uv21_mem_group_name[j]=0;
    }
}

static __attribute__((noinline)) int uv21_mem_slot_in_group(unsigned slot){
    if(uv21_mem_group==0u||!uv21_mem_has_k6cg)return 1;
    flux_uv21_object_t grp_obj;
    uint8_t h[12];
    if(flux_uv21_object_find(&grp_obj,"K6CG")!=1||flux_uv21_object_read(&grp_obj,0u,h,12u))return 1;
    unsigned ng=h[6],nm=(unsigned)h[7]|((unsigned)h[8]<<8);
    if(slot>=nm)return 0;
    unsigned off=12u+ng*12u+slot*7u;
    if(off+7u>grp_obj.len)return 0;
    uint8_t e[7];
    if(flux_uv21_object_read(&grp_obj,off,e,7u))return 0;
    uint32_t mask=(uint32_t)e[4]|((uint32_t)e[5]<<8)|((uint32_t)e[6]<<16);
    return (mask&(1u<<(uv21_mem_group-1u)))!=0u;
}
static __attribute__((noinline)) void uv21_mem_groups_load(void){
    uv21_mem_has_k6cg=0;
    uv21_mem_group_count=6;
    flux_uv21_object_t grp_obj;
    if(flux_uv21_object_find(&grp_obj,"K6CG")==1&&grp_obj.len>=12u){
        uint8_t b[12];
        if(!flux_uv21_object_read(&grp_obj,0u,b,12u)&&b[0]=='K'&&b[1]=='6'&&b[2]=='C'&&b[3]=='G'&&b[4]==1u){
            unsigned ng=b[6];
            if(ng>=1u&&ng<=15u&&(12u+ng*12u)<=grp_obj.len){
                uv21_mem_has_k6cg=1;
                uv21_mem_group_count=(uint8_t)(ng+1u);
            }
        }
    }
    uv21_mem_group_select(uv21_mem_group);
}

static void widget_pane_draw(int dbm) {
    const uint16_t bg=flux_display_color(&flux_uv21_display,FLUX_UI_BG);
    const uint16_t fg=flux_display_color(&flux_uv21_display,FLUX_UI_TEXT);
    const uint16_t accent=flux_display_color(&flux_uv21_display,FLUX_UI_ACCENT);
    const uint16_t dim=flux_display_color(&flux_uv21_display,FLUX_UI_MUTED);
    panel_fill(0,80u,LCD_W,36u,bg);
    panel_fill(0,80u,LCD_W,1u,accent);
    if(widget_pane_mode==1u){
        char line[]="INBOX 0 NEW";
        line[6]=(char)('0'+(uv21_inbox_unread%10u));
        text_draw(4,86u,"WIDGET: INBOX",accent,bg,0);
        text_draw(4,98u,line,uv21_inbox_unread?accent:fg,bg,0);
    }else if(widget_pane_mode==2u){
        char line[]="WF PEAK -120 dBm";
        int v=dbm<0?-dbm:dbm;
        line[8]=dbm<0?'-':' ';
        dec3(line+9,(unsigned)v);
        text_draw(4,86u,"WIDGET: SPECTRUM",accent,bg,0);
        text_draw(4,98u,line,fg,bg,0);
    }else{
        text_draw(4,86u,"WIDGET: MODEM",accent,bg,0);
        text_draw(4,98u,"MODEM READY",dim,bg,0);
    }
}
static void vfo_focus(const flux_theme_layout_t *layout,unsigned y,int chosen,
                      uint16_t accent,uint16_t bg){
    panel_fill(0,y,LCD_W,1,chosen&&(layout->flags&1u)?accent:bg);
    panel_fill(0,y+1,1,34,chosen&&(layout->flags&2u)?accent:bg);
    /* Marker is below the VFO label, above the mode/status strip. */
    panel_fill(17,y+2,7,8,bg);
    if(chosen)for(unsigned r=0;r<8;r++)
        for(unsigned c=0;c<7;c++)if(layout->marker[r]&(0x80u>>c))
            panel_fill(17+c,y+2+r,1,1,accent);
}
static uint8_t uv21_rx_bw;
static __attribute__((noinline)) void home_vfo_draw(const flux_vfo_t *vfo) {
    flux_standby_view_t view;
    flux_standby_view(vfo,&view);
    const uint16_t bg=flux_display_color(&flux_uv21_display,FLUX_UI_BG);
    const uint16_t fg=flux_display_color(&flux_uv21_display,FLUX_UI_TEXT);
    const uint16_t accent=flux_display_color(&flux_uv21_display,FLUX_UI_ACCENT);
    const uint16_t dim=flux_display_color(&flux_uv21_display,FLUX_UI_MUTED);
    const uint32_t step=flux_vfo_step_hz(vfo)/1000u;
    char detail[12]="FM WIDE 05K";
    if(uv21_rx_bw){detail[3]='N';detail[4]='R';detail[5]='W';detail[6]=' ';}
    detail[8]=(char)('0'+step/10u%10u);
    detail[9]=(char)('0'+step%10u);
    for(unsigned side=0;side<2u;side++) {
        const unsigned y=side?80u:20u;
        if(side==1u && widget_pane_mode!=0u){
            widget_pane_draw(widget_last_dbm);
            continue;
        }
        const int chosen=side==view.active;
        const uint16_t ink=chosen?fg:dim;
        /* The K6 focus marker is a thin top/left outline, not a solid
         * highlighted row. Leave both frequency fields on the theme BG. */
        vfo_focus(&home_layout,y,chosen,accent,bg);
        text_draw(4,y+3,side?"B":"A",ink,bg,1);
        text_draw(4,y+15,"VFO",ink,bg,1);
        /* Full home repaint on layout apply clears previous widget anchors. */
        text_draw(home_layout.x[side],y+(home_layout.font[side]==1?7u:2u),
                  view.line[side]+2,ink,bg,home_layout.font[side]);
        text_draw(4,y+26,chosen&&view.tuning?"TUNE       ":detail,ink,bg,0);
    }
    panel_fill(0,146,LCD_W,14,bg);
    text_draw(4,148,view.editing?"MENU SAVE # DEL":
              rx_audio_mode==RX_AUDIO_AUTO?"AUTO: # SQL * STEP":
              "* STEP A/B V MODE",dim,bg,0);
}

#define UV21_LAUNCH_CAPS (FLUX_LAUNCH_BASE|FLUX_LAUNCH_SCAN|FLUX_LAUNCH_DESIGNER|FLUX_LAUNCH_MODULES)
static __attribute__((noinline)) void home_draw(const flux_vfo_t *vfo,int dbm,unsigned selected) {
    (void)selected;
    const uint16_t bg=flux_display_color(&flux_uv21_display,FLUX_UI_BG);
    const uint16_t bar=flux_display_color(&flux_uv21_display,FLUX_UI_SELECTED_BG);
    const uint16_t selected_fg=flux_display_color(&flux_uv21_display,FLUX_UI_SELECTED_TEXT);
    const uint16_t dim=flux_display_color(&flux_uv21_display,FLUX_UI_MUTED);
    fill(0,(flux_rect_t){0,0,LCD_W,LCD_H},bg);
    fill(0,(flux_rect_t){0,0,LCD_W,18},bar);
    text_draw(6,4,"FLUX",selected_fg,bar,1);
    if(uv21_inbox_unread>0u)text_draw(56,4,"!",flux_display_color(&flux_uv21_display,FLUX_UI_ACCENT),bar,1);
    home_battery();
    home_vfo_draw(vfo);
    home_signal(dbm);
#if FLUX_WITH_SURF
    text_draw(4,126,"MENU APPS  EXIT SURF",dim,bg,0);
#else
    text_draw(4,126,"MENU APPS",dim,bg,0);
#endif
}

static int uv21_launcher_skip(const flux_launcher_entry_t *item){
    if(!item)return 1;
    if(item->action==FLUX_LAUNCH_LIGHT)return 1;
#if !FLUX_WITH_EXPLORE
    if(item->action==FLUX_LAUNCH_EXPLORE||
       item->action==FLUX_LAUNCH_EXPLORE_BANDS||
       item->action==FLUX_LAUNCH_SMART_SCAN)return 1;
#endif
#if !FLUX_WITH_SURF
    if(item->action==FLUX_LAUNCH_SURF)return 1;
#endif
    return 0;
}
static unsigned uv21_launcher_count(void){
    unsigned total=flux_launcher_count(UV21_LAUNCH_CAPS),n=0;
    for(unsigned i=0;i<total;i++){
        if(!uv21_launcher_skip(flux_launcher_at(i,UV21_LAUNCH_CAPS)))n++;
    }
    return n;
}
static const flux_launcher_entry_t *uv21_launcher_at(unsigned row){
    unsigned total=flux_launcher_count(UV21_LAUNCH_CAPS);
    for(unsigned i=0;i<total;i++){
        const flux_launcher_entry_t *p=flux_launcher_at(i,UV21_LAUNCH_CAPS);
        if(uv21_launcher_skip(p))continue;
        if(!row--)return p;
    }
    return 0;
}
/* K6-style standalone launcher: one shared app/action list, paged to fit
 * the 128x160 panel. Never advertise DATA until a real UV21 path exists. */
static void launcher_row_draw(unsigned row,unsigned selected){
    const unsigned first=(selected/8u)*8u;
    if(row<first||row>=first+8u)return;
    const flux_launcher_entry_t *item=uv21_launcher_at(row);
    const char *label=item ? item->label : "";
    if(item&&item->action==FLUX_LAUNCH_AUDIO)label=audio_label();
    else if(item&&item->action==FLUX_LAUNCH_LIGHT)label=light_label();
    (void)flux_screen_row(&flux_uv21_display,&flux_uv21_panel,
                22u+(row-first)*14u,14u,label,
                row==selected?FLUX_ROW_SELECTED:FLUX_ROW_NORMAL);
}
static __attribute__((noinline)) void launcher_draw(unsigned selected){
    const unsigned first=(selected/8u)*8u;
    (void)flux_screen_begin(&flux_uv21_display,&flux_uv21_panel,16,"MENU");
    for(unsigned i=0;i<8u;i++)launcher_row_draw(first+i,selected);
    (void)flux_screen_end(&flux_uv21_display,&flux_uv21_panel,14,"MENU OPEN EXIT BACK");
}

static __attribute__((noinline)) void info_draw(void) {
    /* Label chip IDs as probed, not inferred from factory stickers. */
    const flux_status_view_t v={"FLUX DEVICE","AT32F421",
        "BK4829 / 4829 7DASH","3THM 4EXP 5ALL 6SMART","0SET 1MEM 2SNP MMOD",0,FLUX_UI_ACCENT};
    (void)flux_display_status(&flux_uv21_display,&flux_uv21_panel,&v);
}


/* The K6 stable settings IDs and reducer, with board-owned value domains.
 * No raw K6 settings offsets, factory NOR writes or unsupported controls. */
/* Compact target projection of the shared K6 settings groups.
 * The host parity test compares the table with the full generated schema.
 * No unsupported service is admitted by the UV21 menu. */
#define UV21_SETTINGS_ROOT FLUX_GROUP_COUNT
#define UV21_SETTINGS_GROUPS 3u
#define UV21_SETTINGS_ROWS 4u
/* Named constants from the same generated schema; unused labels vanish
 * at link time instead of retaining the complete K6 pointer table. */
#define LABEL(n,s) static const char __attribute__((unused)) uv_setting_##n[]=s;
FLUX_SETTINGS_LABELS(LABEL)
#undef LABEL
#define GROUP(n,id,s) static const char __attribute__((unused)) uv_group_##n[]=s;
FLUX_SETTINGS_GROUPS(GROUP)
#undef GROUP
static uint8_t uv21_rx_bw=0;
static uint8_t uv21_tdr=0;
static uint8_t uv21_ch_disp=0;
static uint8_t uv21_boot_mode=0;
static uint8_t uv21_pwr_save=1;
static const uint8_t settings_groups[UV21_SETTINGS_GROUPS]={FLUX_GROUP_Radio,FLUX_GROUP_Display,FLUX_GROUP_System};
static const uint8_t settings_items[UV21_SETTINGS_GROUPS][UV21_SETTINGS_ROWS]={
    {FLUX_SETTING_Sql,FLUX_SETTING_Step,FLUX_SETTING_Wn,FLUX_SETTING_Tdr},
    {FLUX_SETTING_Abr,FLUX_SETTING_Theme,FLUX_SETTING_ChDisp,FLUX_SETTING_BootMode},
    {FLUX_SETTING_Save,FLUX_SETTING_Tail,FLUX_SETTING_Info,FLUX_SETTING_ChipId}
};
static const char *const settings_labels[UV21_SETTINGS_GROUPS][UV21_SETTINGS_ROWS]={
    {uv_setting_Sql,uv_setting_Step,uv_setting_Wn,uv_setting_Tdr},
    {uv_setting_Abr,uv_setting_Theme,uv_setting_ChDisp,uv_setting_BootMode},
    {uv_setting_Save,"RX AUDIO",uv_setting_Info,uv_setting_ChipId}
};
static unsigned settings_id(unsigned group,unsigned row){
    return settings_items[group][row];
}
static const char *settings_title(unsigned group){
    return group==0?uv_group_Radio:group==1?uv_group_Display:uv_group_System;
}
static unsigned settings_value(unsigned id){
    if(id==FLUX_SETTING_Step)return station_vfo.step_index;
    if(id==FLUX_SETTING_Theme)return flux_theme_current();
    if(id==FLUX_SETTING_Sql)return rx_sql_index;
    if(id==FLUX_SETTING_Wn)return uv21_rx_bw;
    if(id==FLUX_SETTING_Tdr)return uv21_tdr;
    if(id==FLUX_SETTING_ChDisp)return uv21_ch_disp;
    if(id==FLUX_SETTING_BootMode)return uv21_boot_mode;
    if(id==FLUX_SETTING_Save)return uv21_pwr_save;
    if(id==FLUX_SETTING_Tail)return rx_audio_mode;
    if(id==FLUX_SETTING_Info||id==FLUX_SETTING_ChipId)return 0u;
    return surf_backlight_time==0?0:surf_backlight_time==6?1:
           surf_backlight_time==24?3:2;
}
static unsigned settings_count(unsigned id){
    if(id==FLUX_SETTING_Theme)return FLUX_THEME_COUNT;
    if(id==FLUX_SETTING_Abr||id==FLUX_SETTING_Save)return 4u;
    if(id==FLUX_SETTING_Wn||id==FLUX_SETTING_Tdr||id==FLUX_SETTING_BootMode)return 2u;
    if(id==FLUX_SETTING_Info||id==FLUX_SETTING_ChipId)return 1u;
    return 3u;
}
static void settings_apply(unsigned id,unsigned v){
    if(id==FLUX_SETTING_Step)station_vfo.step_index=(uint8_t)v;
    else if(id==FLUX_SETTING_Theme)(void)flux_theme_select(v);
    else if(id==FLUX_SETTING_Sql){rx_sql_index=(uint8_t)v;rx_audio_rearm();}
    else if(id==FLUX_SETTING_Tail)rx_audio_set_mode((uint8_t)(v%3u));
    else if(id==FLUX_SETTING_Wn){
        uv21_rx_bw=(uint8_t)(v&1u);
        const flux_rf_t rf={0};
        flux_rf_tune_rx(&rf,flux_vfo_current(&station_vfo),uv21_rx_bw?FLUX_RF_NARROW:FLUX_RF_WIDE);
    }else if(id==FLUX_SETTING_Tdr)uv21_tdr=(uint8_t)(v&1u);
    else if(id==FLUX_SETTING_ChDisp)uv21_ch_disp=(uint8_t)(v%3u);
    else if(id==FLUX_SETTING_BootMode)uv21_boot_mode=(uint8_t)(v&1u);
    else if(id==FLUX_SETTING_Save)uv21_pwr_save=(uint8_t)(v&3u);
    else if(id==FLUX_SETTING_Abr){
        static const uint8_t units[]={0,6,12,24};
        surf_backlight_time=units[v];surf_note_activity();gpio_set(LCD_BL,1);
    }
}
/* Target binding for shared screen chrome; keep callsites compact. */
static __attribute__((noinline)) void app_begin(const char *title){
    (void)flux_screen_begin(&flux_uv21_display,&flux_uv21_panel,16,title);
}
static __attribute__((noinline)) void app_row(unsigned y,unsigned h,const char *label,unsigned style){
    (void)flux_screen_row(&flux_uv21_display,&flux_uv21_panel,y,h,label,style);
}
static __attribute__((noinline)) void app_end(const char *footer){
    (void)flux_screen_end(&flux_uv21_display,&flux_uv21_panel,16,footer);
}
static __attribute__((noinline)) void settings_draw(unsigned group,unsigned row,unsigned editing,unsigned candidate){
    if(group==UV21_SETTINGS_ROOT){
        app_begin("SETTINGS");
        for(unsigned i=0;i<UV21_SETTINGS_GROUPS;i++)
            app_row(18+i*20,20,settings_title(i),
                    i==row?FLUX_ROW_SELECTED:FLUX_ROW_NORMAL);
        app_end("MENU OPEN / EXIT BACK");
        return;
    }
    app_begin(settings_title(group));
    for(unsigned i=0;i<UV21_SETTINGS_ROWS;i++){
        unsigned id=settings_id(group,i),v=(i==row&&editing)?candidate:settings_value(id);
        unsigned y=18+i*28;int chosen=i==row;
        unsigned style=chosen?FLUX_ROW_SELECTED:FLUX_ROW_NORMAL;
        char step[]="000 kHz",sql[]="-000 dBm";const char*value;
        if(id==FLUX_SETTING_Step){
            static const unsigned khz[]={5,10,25};
            dec3(step,khz[v%3u]);value=step;
        }else if(id==FLUX_SETTING_Sql){
            dec3(sql+1,(unsigned)-rx_sql_open_dbm[v%3u]);value=sql;
        }else if(id==FLUX_SETTING_Abr){
            static const char*const labels[]={"ALWAYS","30 SEC","60 SEC","120 SEC"};
            value=labels[v%4u];
        }else if(id==FLUX_SETTING_Wn){
            value=(v&1u)?"NARROW":"WIDE";
        }else if(id==FLUX_SETTING_Tdr||id==FLUX_SETTING_BootMode){
            if(id==FLUX_SETTING_Tdr)value=(v&1u)?"ON":"OFF";
            else value=(v&1u)?"SURF":"HOME";
        }else if(id==FLUX_SETTING_ChDisp){
            static const char*const labels[]={"NAME","FREQ","CH+FRQ"};
            value=labels[v%3u];
        }else if(id==FLUX_SETTING_Save){
            static const char*const labels[]={"OFF","1:1","1:2","1:4"};
            value=labels[v%4u];
        }else if(id==FLUX_SETTING_Tail){
            static const char*const labels[]={"OFF","MON","AUTO"};
            value=labels[v%3u];
        }else if(id==FLUX_SETTING_Info){
            value="AT32F421";
        }else if(id==FLUX_SETTING_ChipId){
            value="BK4829 4829";
        }else value=(!editing||!chosen)&&flux_theme_custom_active()?"CUSTOM":flux_theme_name(v);
        app_row(y,13,settings_labels[group][i],style);
        app_row(y+13,13,value,style);
    }
    app_end(editing?"MENU SAVE / EXIT CANCEL":"MENU EDIT / EXIT BACK");
}
/* Preserve just a scalar ID across the module's exclusive arena session. */
static uint8_t catalog_resume_id=255u;
static uint8_t catalog_feedback;
/* Read-only catalog inspection and authenticated launch request. */
static __attribute__((noinline)) void catalog_draw(const flux_module_browser_t *b,const uint8_t *ids,const char *names,int valid){
    app_begin("FLUX MODULES");
    if(!b->count)
        app_row(24,14,valid?"NO MODULES":"NO VALID LIBRARY",FLUX_ROW_NORMAL);
    for(unsigned i=0;i<flux_module_browser_visible(b);i++){
        unsigned j=b->first+i;char label[18]=" 000 MODULE";
        label[0]=j==b->selected?'>':' ';
        dec3(label+1,ids[j]);
        const char *name=names+j*FLUX_CATALOG_NAME;
        if(name[0]){
            unsigned k=0;
            for(;k<FLUX_CATALOG_NAME && name[k];k++)label[5+k]=name[k];
            label[5+k]=0;
        }
        app_row(18+15*i,15,label,j==b->selected?FLUX_ROW_SELECTED:FLUX_ROW_NORMAL);
    }
    app_end(catalog_feedback==2?"MODULE REFUSED / EXIT":
            catalog_feedback==1?"RETURNED / MENU RUN":"MENU RUN / EXIT");
}

/* One-record memory view keeps RAM usage independent of pack length. */
static __attribute__((noinline)) void memory_draw(const flux_rx_mem_view_t *v,unsigned index,int valid){
    char title[16]="FLUX MEMORIES";
    if(uv21_mem_group>0u && uv21_mem_group_name[0]){
        unsigned pos=4u;
        title[0]='M';title[1]='E';title[2]='M';title[3]=':';
        for(unsigned i=0;i<11u && uv21_mem_group_name[i];i++)title[pos++]=uv21_mem_group_name[i];
        title[pos]=0;
    }
    app_begin(title);
    flux_rx_memory_t m;
    if(!valid||!v->count||flux_rx_mem_get(v,index,&m,uv21_rx_ranges,UV21_RX_N)){
        app_row(35,16,valid?"NO MEMORIES":"NO VALID PACK",FLUX_ROW_NORMAL);
    }else{
        char freq[]="000.000000 MHz";
        dec3(freq,m.hz/1000000u);dec3(freq+4,m.hz/1000u%1000u);dec3(freq+7,m.hz%1000u);
        app_row(34,20,m.name[0]?m.name:"UNNAMED",FLUX_ROW_SELECTED);
        app_row(63,18,freq,FLUX_ROW_NORMAL);
        app_row(93,16,m.skip?"RX ONLY / SKIP":"RX ONLY",FLUX_ROW_MUTED);
        char pos[]="0000 / 0000";
        pos[0]='0'+(index+1)/1000u;dec3(pos+1,index+1);
        pos[7]='0'+v->count/1000u;dec3(pos+8,v->count);
        app_row(113,16,pos,FLUX_ROW_MUTED);
    }
    app_end("MENU RECALL / EXIT");
}

static const uint16_t snapshot_lights[]={0,30,60,120};
static int snapshot_decode(void *out,const uint8_t *b,unsigned n){
    return !flux_station_decode(out,b,n,uv21_rx_ranges,UV21_RX_N,
                    snapshot_lights,sizeof snapshot_lights/sizeof *snapshot_lights);
}
static __attribute__((noinline)) void snapshot_draw(const flux_station_snapshot_t*s,unsigned id){
    char title[]="SNAPSHOT 000";dec3(title+9,id);
    int valid=id<255u;
    app_begin(valid?title:"STATION SNAPSHOT");
    if(!valid){
        app_row(40,16,"NO VALID SNAPSHOT",FLUX_ROW_NORMAL);
    }else{
        for(unsigned i=0;i<2;i++){
            char f[]="A 000.000000 MHz";f[0]='A'+i;
            dec3(f+2,s->hz[i]/1000000u);dec3(f+6,s->hz[i]/1000u%1000u);
            dec3(f+9,s->hz[i]%1000u);
            app_row(26+i*24,20,f,i==s->active?FLUX_ROW_SELECTED:FLUX_ROW_NORMAL);
        }
        char step[]="STEP 000 kHz";dec3(step+5,s->step_hz/1000u);
        app_row(80,16,step,FLUX_ROW_NORMAL);
        char light[]="LIGHT 000 SEC";dec3(light+6,s->light_seconds);
        app_row(101,16,s->light_seconds==FLUX_STATION_LIGHT_UNSET?"LIGHT UNCHANGED":
            s->light_seconds?light:"LIGHT ALWAYS ON",FLUX_ROW_NORMAL);
    }
    app_end(valid?"UP/DN / MENU APPLY":"EXIT: BACK");
}

/* Designer: preview a real semantic composition before applying the
 * stored FPA1 asset. This is a color projection, not K6 bitmap/layout editing.
 * The current theme remains unchanged until MENU commits. */
static __attribute__((noinline)) void palette_draw(const flux_theme_design_t *design,unsigned id){
    const uint16_t *colors=design->colors;
    char title[]="DESIGNER 000";
    dec3(title+9,id);
    int valid=id<255u;
    app_begin(valid?title:"DESIGNER");
    static const char*const labels[]={"BACKGROUND","FOREGROUND","ACCENT","MUTED",
        "SIGNAL","WATERFALL","WARNING"};
    if(!valid)app_row(40,16,"NO VALID PALETTE",FLUX_ROW_NORMAL);
    else {
        const uint16_t bg=colors[FLUX_THEME_DESIGN_BG],fg=colors[FLUX_THEME_DESIGN_TEXT];
        const uint16_t accent=colors[FLUX_THEME_DESIGN_ACCENT];
        panel_fill(3,20,122,35,bg);
        panel_fill(3,20,122,9,accent);
        text_draw(6,21,"FLUX / PREVIEW",bg,accent,0);
        text_draw(6,31,"A",fg,bg,1);
        text_draw(design->layout.x[0],design->layout.font[0]==1?35:30,
                  "439.500",fg,bg,design->layout.font[0]);
        if(design->layout.flags&1u)panel_fill(4,30,120,1,accent);
        if(design->layout.flags&2u)panel_fill(4,30,1,23,accent);
        for(unsigned r=0;r<8;r++)for(unsigned c=0;c<7;c++)
            if(design->layout.marker[r]&(0x80u>>c))
                panel_fill(17+c,32+r,1,1,accent);
        panel_fill(7,48,30,3,colors[FLUX_THEME_DESIGN_SIGNAL]);
        for(unsigned i=0;i<FLUX_THEME_DESIGN_ROLE_COUNT;i++){
            unsigned y=57+12*i;
            flux_display_text(&flux_uv21_display,&flux_uv21_panel,(flux_rect_t){0,(uint16_t)y,88,11},labels[i],
                FLUX_UI_TEXT,FLUX_UI_BG);
            fill(0,(flux_rect_t){92,(uint16_t)y,34,10},colors[i]);
        }
    }
    app_end(valid?"UP/DN / MENU APPLY":"EXIT: BACK");
}

/* Temporary receive-only diagnostic: K6 lens and shared peak-policy state.
 * This still lacks the complete K6 SURF application, interactive peak jump,
 * repeater overlays and SURF-IQ. The RF service is owned by this one
 * foreground session and must never transmit. */
#define SCAN_BINS FLUX_SURF_LENS_BINS
#define SCAN_ROWS 12u
/* The synchronous spectrum app owns the foreground arena until return.
 * The native SURF caller has already relinquished its state; neither
 * module execution nor catalog reads may occur during this session.
 * Leave the UART line buffer at the top of the arena untouched. */
#define SCAN_BEST_UNIT_HZ 250
#define SCAN_QUICK_MATCH_HZ 30000u
#define SCAN_PEAK_SLOTS 8u
typedef struct {
    flux_surf_peak_t peaks[SCAN_PEAK_SLOTS];
    int16_t best_delta[SCAN_BINS];
    uint8_t history[SCAN_BINS*SCAN_ROWS];
    uint8_t bins[SCAN_BINS],prior[SCAN_BINS];
#if FLUX_WITH_EXPLORE
    ex_t explore;
    ex_cand_t candidates[16];
    flux_ex_observer_t observer;
#endif
} flux_spectrum_workspace_t;
_Static_assert(sizeof(flux_spectrum_workspace_t)<=ARENA_BYTES-UM_LINE_MAX,
               "spectrum scratch must not overlap console line");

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

#if FLUX_WITH_EXPLORE
/* Fresh settled probes only. The ordinary SURF caret cache is not
 * evidence of activity or silence. Each active anchor is sampled once
 * per sweep; new detections have a separate two-probe budget. */
static unsigned explore_probe(flux_spectrum_workspace_t *w,const flux_rf_t *rf,
                          uint32_t anchor,int floor,uint32_t now){
    flux_rf_tune_rx(rf,anchor,FLUX_RF_WIDE);
    flux_rf_wait_us(rf,12000u);
    int dbm=flux_rf_rssi_dbm(rf);
    unsigned state=dbm>=floor+10?FLUX_EX_PRESENT:
                   dbm<=floor+5?FLUX_EX_ABSENT:FLUX_EX_UNKNOWN;
    if(flux_ex_observe(&w->observer,&w->explore,anchor,
                        now,state,dbm)){
        con_puts("flux explore over");con_kv_hex("hz",anchor,8);con_nl();
    }
    return state;
}
static int explore_sweep(flux_spectrum_workspace_t *w,const flux_rf_t *rf,
                         uint32_t hz,uint32_t t0,unsigned floor){
    flux_ex_observer_expire(&w->observer,(uptime_ticks()-t0)/10u);
    if(!floor)return 1;
    for(unsigned k=0;k<FLUX_EX_OBS_SLOTS;k++){
        if(scan_key_exit())return 0;
        uint32_t anchor=w->observer.track[k].hz;
        if(anchor)explore_probe(w,rf,anchor,(int)floor-174,(uptime_ticks()-t0)/10u);
    }
    unsigned budget=2;
    for(unsigned i=0;i<SCAN_BINS&&budget;i++){
        if(!flux_surf_is_peak(w->bins,SCAN_BINS,i,floor))continue;
        unsigned a,z;
        flux_surf_peak_plateau(w->bins,SCAN_BINS,i,FLUX_SURF_LENS_HALF_BINS,8u,&a,&z);
        uint32_t f=(uint32_t)((int32_t)hz+
            ((int32_t)w->best_delta[a]+w->best_delta[z])*SCAN_BEST_UNIT_HZ/2);
        unsigned match=0;
        for(unsigned k=0;k<FLUX_EX_OBS_SLOTS;k++){
            uint32_t x=w->observer.track[k].hz;
            if(x&&(x>f?x-f:f-x)<=FLUX_EX_OBS_MATCH_HZ)match=1;
        }
        if(match)continue;
        if(scan_key_exit())return 0;
        budget--;explore_probe(w,rf,f,(int)floor-174,(uptime_ticks()-t0)/10u);
    }
    return 1;
}
static void explore_results(ex_t *e){
    unsigned n=ex_view_n(e),selected=0;
    uint32_t start=uptime_ticks();
    con_puts("flux explore results");con_kv_dec("count",n);con_nl();
    for(;;){
        app_begin("EXPLORE RESULTS");
        if(!n)app_row(28,18,"NO CANDIDATES",FLUX_ROW_NORMAL);
        unsigned top=selected>=7?selected-6:0;
        ex_cand_t *rows[7];
        unsigned count=ex_view_rows(e,top,rows,7);
        for(unsigned i=0;i<count;i++){
            const ex_cand_t *c=rows[i];
            char line[]="000.000000 ? 000";
            dec3(line,c->hz/1000000u);dec3(line+4,c->hz/1000u%1000u);
            dec3(line+7,c->hz%1000u);line[11]=c->grade;
            dec3(line+13,c->overs>999?999:c->overs);
            app_row(18+17*i,16,line,top+i==selected?FLUX_ROW_SELECTED:FLUX_ROW_NORMAL);
            if(top+i==selected){
                con_puts("flux explore row");con_kv_hex("hz",c->hz,8);
                con_kv_dec("overs",c->overs);con_nl();
            }
        }
        app_end("GRADE / OVERS / EXIT");
        for(;;){
            surf_check_power_off();
            if((uint32_t)(uptime_ticks()-start)>=600000u)return;
            keys_poll();
            key_event_t ev;
            if(keys_pop(&ev)){
                surf_note_activity();
                flux_key_event_t k=portable_key(ev);
                if(k.kind!=FLUX_KEY_PRESS&&k.kind!=FLUX_KEY_REPEAT)continue;
                if(k.key==FLUX_KEY_EXIT)return;
                if(n&&(k.key==FLUX_KEY_UP||k.key==FLUX_KEY_DOWN)){
                    selected=(selected+(k.key==FLUX_KEY_UP?n-1u:1u))%n;break;
                }
            }
            delay_ms(10);
        }
    }
}
static int priority_rx_ok(void *ctx,uint32_t hz){
    (void)ctx;
    return flux_vfo_valid(hz,uv21_rx_ranges,UV21_RX_N);
}
static int priority_decode(void *out,const uint8_t *b,unsigned n){
    return flux_priority_decode(out,b,n,priority_rx_ok,0);
}
/* Continuous regional raster discovery. The existing shared observer
 * and ranker are identical to the local lens path. Active anchors keep
 * their discovery floor, never another band's floor; only fresh settled
 * probes count as presence/absence. Coarse floor policy is experimental. */
/* Keep the scan-only floor/history arrays out of the permanent VFO
 * foreground stack frame under full LTO. The scan owns their lifetime. */
typedef union {
    flux_scan_key_t keys[28];
    struct {
        uint8_t bins[32],scratch[32],anchor_block[FLUX_EX_OBS_SLOTS];
        flux_ex_floor_t floors[28];
        flux_priority_memories_t priorities;
    } run;
} flux_band_scratch_t;
_Static_assert(sizeof(flux_spectrum_workspace_t)<=FLUX_UV21_BAND_SCRATCH_OFFSET,
               "band scan workspace must not overlap band scratch");
_Static_assert(FLUX_UV21_BAND_SCRATCH_OFFSET%_Alignof(flux_band_scratch_t)==0,
               "band scratch alignment");
_Static_assert(FLUX_UV21_BAND_SCRATCH_OFFSET+sizeof(flux_band_scratch_t)<=ARENA_BYTES-UM_LINE_MAX,
               "band scan scratch must not overlap UART line");
/* The storage reader and result renderer run outside the scan frame,
 * so their stack peaks do not accumulate with the long-lived scan loop. */
static __attribute__((noinline)) int band_workspace_prepare(int smart,flux_smart_scan_t *policy){
    flux_band_scratch_t *mem=(flux_band_scratch_t *)(void *)(arena+FLUX_UV21_BAND_SCRATCH_OFFSET);
    if(smart&&!policy->count){
        if(!flux_smart_init(policy,28))return 0;
        /* Asset must match the exact discovery raster, never retune from data. */
        flux_scan_key_t *keys=mem->keys;
        flux_ex_band_cursor_t c={0};
        for(unsigned i=0;i<28;i++){
            uint32_t first,step;
            unsigned n=flux_ex_band_chunk(0,&c,32,&first,&step);
            if(!n)return 0;
            keys[i].first=first;keys[i].step=n>1?step:0;keys[i].count=(uint16_t)n;
        }
        if(c.part||c.offset)return 0;
        unsigned id=flux_uv21_history_load(policy,keys,28);
        con_puts("flux smart history");con_kv_dec("id",id);con_nl();
    }
    /* History keys are dead; initialize the overlapping run workspace
     * before any asset reads and before taking ownership of low arena. */
    for(unsigned i=0;i<FLUX_EX_OBS_SLOTS;i++)mem->run.anchor_block[i]=0;
    for(unsigned i=0;i<28u;i++)mem->run.floors[i]=(flux_ex_floor_t){0};
    mem->run.priorities.count=0;
    flux_priority_memories_t *priorities=&mem->run.priorities;
    if(smart){
        unsigned id=flux_uv21_asset_next(255u,1,FLUX_PRIORITY_BYTES,priority_decode,priorities);
        con_puts("flux smart priorities");con_kv_dec("id",id);
        con_kv_dec("count",priorities->count);con_nl();
    }
    return 1;
}
static __attribute__((noinline)) void flux_uv21_explore_bands(uint32_t restore_hz,int smart,flux_smart_scan_t *policy){
    flux_spectrum_workspace_t *w=(flux_spectrum_workspace_t *)(void *)arena;
    const flux_rf_t rf={0};
    flux_ex_band_cursor_t cursor={0};
    flux_band_scratch_t *mem=(flux_band_scratch_t *)(void *)(arena+FLUX_UV21_BAND_SCRATCH_OFFSET);
    unsigned block=0;
    uint8_t priority_cursor=0;
    uint8_t *bins=mem->run.bins,*scratch=mem->run.scratch,*anchor_block=mem->run.anchor_block;
    flux_ex_floor_t *floors=mem->run.floors;
    flux_priority_memories_t *priorities=&mem->run.priorities;
    /* Asset reads used arena; initialize scan workspace only afterwards. */
    ex_init(&w->explore,w->candidates,16);
    flux_ex_observer_init(&w->observer);
    flux_ex_clock_t clock={.ticks=uptime_ticks()};
    uint32_t blocks=0;
    con_puts("flux explore bands start");con_nl();
    app_begin(smart?"SMART EXPLORE":"EXPLORE ALL BANDS");
    if(smart){con_puts("flux smart start");con_nl();}
    app_end("EXIT RESULTS");
    for(;;){
        surf_check_power_off();
        if(scan_key_exit())break;
        uint32_t first,step;
        if(smart){
            flux_priority_choice_t choice;
            if(!flux_priority_next(policy,priorities,&priority_cursor,&choice))break;
            if(choice.kind==FLUX_PRIORITY_MEMORY){
                /* Exact RX visit, not a discovery block or inferred over.
                 * Two settled samples against the user's RSSI threshold.
                 * No carrier identity, audio opening, or scan-score update. */
                if(!priority_rx_ok(0,choice.value))break;
                flux_rf_tune_rx(&rf,choice.value,FLUX_RF_WIDE);
                flux_rf_wait_us(&rf,12000u);
                int a=flux_rf_rssi_dbm(&rf);
                if(scan_key_exit())goto band_done;
                flux_rf_wait_us(&rf,12000u);
                int b=flux_rf_rssi_dbm(&rf);
                if(scan_key_exit())goto band_done;
                int level=rx_sql_open_dbm[rx_sql_index];
                unsigned active=a>=level&&b>=level;
                char line[]="PRI 000.000 ---";
                dec3(line+4,choice.value/1000000u);
                dec3(line+8,choice.value/1000u%1000u);
                if(active){line[12]='H';line[13]='O';line[14]='T';}
                app_row(62,20,line,FLUX_ROW_NORMAL);
                con_puts("flux smart priority");con_kv_hex("hz",choice.value,8);
                con_kv_dec("active",active);con_nl();
                continue;
            }
            block=choice.value;
            if(block>=28)break;
            /* ALL raster has 13/2/13 blocks. Select the requested block
             * by its canonical segment and offset, preserving floor history. */
            cursor.part=block<13?0:block<15?1:2;
            cursor.offset=(uint16_t)((block-(cursor.part==0?0:cursor.part==1?13:15))*32u);
        }
        unsigned n=flux_ex_band_chunk(0,&cursor,32,&first,&step);
        if(!n)break;
        /* Validate every batch against one receive range before tuning. */
        uint32_t last=first+(n-1u)*step,lo,hi;
        if(!receive_window(first+(last-first)/2u,(last-first)/2u,&lo,&hi))break;
        for(unsigned i=0;i<n;i++){
            surf_check_power_off();
            if(scan_key_exit())goto band_done;
            flux_rf_tune_rx(&rf,first+i*step,FLUX_RF_WIDE);
            flux_rf_wait_us(&rf,3000u);
            int dbm=flux_rf_rssi_dbm(&rf)+174;
            bins[i]=(uint8_t)(dbm<1?1:dbm>255?255:dbm);
        }
        unsigned measured=flux_surf_floor_quartile(bins,scratch,n,0);
        unsigned prior=floors[block].level;
        unsigned floor=flux_ex_floor_update(&floors[block],measured);
        uint32_t now=flux_ex_clock_update(&clock,uptime_ticks());
        flux_ex_observer_expire(&w->observer,now);
        /* A big floor rise invalidates old evidence rather than fabricating
         * a completed transmission. Other blocks keep their own baselines. */
        if(prior && floor>=prior+10u)
            for(unsigned k=0;k<FLUX_EX_OBS_SLOTS;k++)
                if(anchor_block[k]==block)w->observer.track[k].hz=0;
        unsigned active=0;
        for(unsigned k=0;k<FLUX_EX_OBS_SLOTS;k++){
            surf_check_power_off();
            if(scan_key_exit())goto band_done;
            if(w->observer.track[k].hz){
                unsigned observed=explore_probe(w,&rf,w->observer.track[k].hz,(int)floors[anchor_block[k]].level-174,flux_ex_clock_update(&clock,uptime_ticks()));
                if(anchor_block[k]==block&&observed==FLUX_EX_PRESENT)active=1;
            }
        }
        unsigned budget=2;
        /* Rotate the first probe index each block to avoid always
         * favoring its lowest channel when multiple peaks are present. */
        for(unsigned j=0;j<n&&budget;j++){
            unsigned i=(j+blocks)%n;
            if(!flux_surf_is_peak(bins,n,i,floor))continue;
            uint32_t f=first+i*step;
            unsigned match=0;
            for(unsigned k=0;k<FLUX_EX_OBS_SLOTS;k++){
                uint32_t x=w->observer.track[k].hz;
                if(x&&(x>f?x-f:f-x)<=FLUX_EX_OBS_MATCH_HZ)match=1;
            }
            if(match)continue;
            surf_check_power_off();
            if(scan_key_exit())goto band_done;
            budget--;
            if(explore_probe(w,&rf,f,(int)floor-174,flux_ex_clock_update(&clock,uptime_ticks()))==FLUX_EX_PRESENT)active=1;
            for(unsigned k=0;k<FLUX_EX_OBS_SLOTS;k++)
                if(w->observer.track[k].hz==f)anchor_block[k]=(uint8_t)block;
        }
        if(smart){
            unsigned state=FLUX_SMART_QUIET;
            /* A coarse peak without a confirmed settled observation is
             * unknown rather than quiet. Only tracked settled carriers
             * increase the activity estimate. */
            for(unsigned i=0;i<n;i++)
                if(flux_surf_is_peak(bins,n,i,floor))state=FLUX_SMART_UNKNOWN;
            if(active)state=FLUX_SMART_ACTIVE;
            flux_smart_observe(policy,block,state);
            con_puts("flux smart block");con_kv_dec("id",block);
            con_kv_dec("activity",policy->channel[block].activity);con_nl();
        }
        blocks++;
        if(!smart){
            if(!cursor.part&&!cursor.offset)block=0;
            else if(++block>=28u)break;
        }
        /* Redraw/telemetry at segment boundaries or every fourth block. */
        if(!(blocks&3u)||!cursor.offset){
            char line[]="000.000 MHz";
            dec3(line,first/1000000u);dec3(line+4,first/1000u%1000u);
            app_row(38,20,line,FLUX_ROW_SELECTED);
            con_puts("flux explore block");con_kv_hex("hz",first,8);
            con_kv_dec("count",n);con_kv_dec("blocks",blocks);con_nl();
        }
    }
band_done:
    flux_rf_tune_rx(&rf,restore_hz,FLUX_RF_WIDE);
    flux_ex_observer_init(&w->observer);
    if(smart){
        /* Offline export, not a write. Complete 28 indexed rows only. */
        con_puts("flux smart history begin");con_nl();
        for(unsigned i=0;i<28;i++){
            con_puts("flux smart history row");con_kv_dec("id",i);
            con_kv_dec("activity",policy->channel[i].activity);
            con_kv_dec("pin",policy->channel[i].pinned);con_nl();
        }
        con_puts("flux smart history end");con_nl();
    }
    con_puts("flux explore bands end");con_kv_dec("blocks",blocks);con_nl();
}
#endif /* FLUX_WITH_EXPLORE */
static __attribute__((noinline)) void flux_uv21_spectrum(uint32_t hz,int exploring) {
    uint16_t offsets[FLUX_SURF_LENS_HALF_BINS+1u];
    if(!flux_surf_lens_offsets(offsets,0u))return;
    uint32_t lo,hi;
    if(!receive_window(hz,(uint32_t)offsets[FLUX_SURF_LENS_HALF_BINS]*
                         FLUX_SURF_LENS_UNIT_HZ,&lo,&hi)) {
        con_puts("flux scan invalid range");con_nl();
        return;
    }
    flux_spectrum_workspace_t *work=(flux_spectrum_workspace_t *)(void *)arena;
    /* Fully initialize scratch: previous owner may have held a module
     * or catalog. Do not retain any pointers on return. */
    for(unsigned i=0;i<sizeof(*work);i++)((uint8_t *)work)[i]=0;
#if FLUX_WITH_EXPLORE
    if(exploring){ex_init(&work->explore,work->candidates,16);flux_ex_observer_init(&work->observer);}
#else
    (void)exploring;
#endif
    const flux_rf_t rf={0};
    /* Shared candidate/floor/caret policy with bounded immediate probes.
     * Fine-bin sub-sampling and peak-jump selection are still pending. */
    uint8_t scratch[SCAN_BINS];
    char label[]="LENS 000.000";
    dec3(label+5,hz/1000000u);dec3(label+9,hz/1000u%1000u);
    const flux_rect_t sp={0,18,LCD_W,57},wf={0,79,LCD_W,SCAN_ROWS};
    const flux_spectrum_t spectrum={work->bins,SCAN_BINS};
    const flux_waterfall_t waterfall={work->history,SCAN_BINS,SCAN_ROWS,SCAN_BINS,
                                     0,sizeof(work->history)};
    fill(0,(flux_rect_t){0,0,LCD_W,LCD_H},flux_display_color(&flux_uv21_display,FLUX_UI_BG));
    (void)flux_display_text(&flux_uv21_display,&flux_uv21_panel,(flux_rect_t){0,0,LCD_W,12},
        label,FLUX_UI_ACCENT,FLUX_UI_BG);
    (void)flux_display_text(&flux_uv21_display,&flux_uv21_panel,(flux_rect_t){0,137,LCD_W,12},
        exploring?"EXPLORE / X RESULTS":"K6 LENS / EXIT",FLUX_UI_TEXT,FLUX_UI_BG);
    con_puts("flux scan start");con_kv_hex("hz",hz,8);con_nl();
    if(exploring){con_puts("flux explore start");con_nl();}
    unsigned head=0,frames=0,prior_floor=0;
    uint32_t t0=uptime_ticks(),last_decay=t0,last_refine_hint=0;
    while((uint32_t)(uptime_ticks()-t0)<200000u) { /* max 20 s */
        if(scan_key_exit())break;
        unsigned quick_budget=FLUX_SURF_PEAK_CONFIRM_LIMIT,immediate=0;
        for(unsigned i=0;i<SCAN_BINS;i++) {
            surf_check_power_off();
            if(scan_key_exit())goto finished;
            uint32_t sample_hz=flux_surf_lens_frequency(hz,offsets,i,lo,hi);
            if(!sample_hz) {work->bins[i]=0;work->best_delta[i]=0;continue;}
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
                   flux_surf_peak_confirm_rise(dbm,work->prior[i],
                       (int)prior_floor,1,(int)quick_budget,0,
                       flux_surf_peak_good(work->peaks,SCAN_PEAK_SLOTS,
                                           best_hz,SCAN_QUICK_MATCH_HZ))) {
                    fast_done=1;quick_budget--;
                    flux_rf_wait_us(&rf,9000u);
                    int settled=flux_rf_rssi_dbm(&rf);
                    int encoded=settled+174;
                    if(encoded<1)encoded=1;
                    if(encoded>255)encoded=255;
                    flux_surf_offer_t fast=flux_surf_peak_offer(
                        work->peaks,SCAN_PEAK_SLOTS,best_hz,60u,
                        SCAN_QUICK_MATCH_HZ,(uint8_t)encoded,
                        (int)prior_floor-174,6u,0);
                    if(fast.committed && flux_surf_peak_good(work->peaks,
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
            work->best_delta[i]=(int16_t)(((int32_t)best_hz-(int32_t)hz)/
                                            SCAN_BEST_UNIT_HZ);
            int level=dbm+174;  /* same 0=unknown encoding as K6 SURF */
            work->bins[i]=(uint8_t)(level<1?1:level>255?255:level);
        }
        unsigned floor=flux_surf_floor_quartile(work->bins,scratch,SCAN_BINS,0u);
        /* K6's shared refinement decision, as a diagnostic only. It does
         * not retune, open the speaker, or claim interactive SURF parity. */
        unsigned refine_a,refine_z;
        uint32_t refine_hint=0;
        if(flux_surf_peak_refine_bins(work->bins,offsets,SCAN_BINS,
                                      FLUX_SURF_LENS_HALF_BINS,8u,hz,lo,hi,
                                      20000u,&refine_a,&refine_z)) {
            uint32_t left=(uint32_t)((int32_t)hz+
                (int32_t)work->best_delta[refine_a]*SCAN_BEST_UNIT_HZ);
            uint32_t right=(uint32_t)((int32_t)hz+
                (int32_t)work->best_delta[refine_z]*SCAN_BEST_UNIT_HZ);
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
        for(unsigned i=0;i<SCAN_BINS;i++)work->prior[i]=work->bins[i];
        prior_floor=floor;
        int floor_dbm=(int)floor-174;
        unsigned probes=0,confirmed=0;
        for(unsigned i=0;i<SCAN_BINS && probes<quick_budget;i++) {
            if(!flux_surf_is_peak(work->bins,SCAN_BINS,i,floor))continue;
            unsigned a,z;
            flux_surf_peak_plateau(work->bins,SCAN_BINS,i,
                                   FLUX_SURF_LENS_HALF_BINS,8u,&a,&z);
            /* Coarse bins must carry the strongest actual RF read into
             * shared peak confirmation, not the logarithmic bin center. */
            uint32_t left=(uint32_t)((int32_t)hz+
                (int32_t)work->best_delta[a]*SCAN_BEST_UNIT_HZ);
            uint32_t right=(uint32_t)((int32_t)hz+
                (int32_t)work->best_delta[z]*SCAN_BEST_UNIT_HZ);
            if(!left || !right)continue;
            uint32_t center=(left+right)>>1;
            if(flux_surf_peak_good(work->peaks,SCAN_PEAK_SLOTS,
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
                work->peaks,SCAN_PEAK_SLOTS,center,10u,5000u,
                (uint8_t)encoded,floor_dbm,6u,0);
            if(offered.committed &&
               flux_surf_peak_good(work->peaks,SCAN_PEAK_SLOTS,center,5000u))
                confirmed++;
        }
#if FLUX_WITH_EXPLORE
        if(exploring&&!explore_sweep(work,&rf,hz,t0,floor))goto finished;
#endif
        const uint32_t now=uptime_ticks();
        uint32_t elapsed=(now-last_decay)/1000u; /* 100 ms/caret unit */
        if(elapsed) {
            last_decay+=elapsed*1000u;
            flux_surf_peak_decay(work->peaks,SCAN_PEAK_SLOTS,elapsed);
        }
        /* Only now convert the K6 RSSI levels to normalized display ink.
         * K6 and UV-21 peak qualification both use the *unscaled* samples. */
        for(unsigned i=0;i<SCAN_BINS;i++) {
            int dbm=(int)work->bins[i]-174;
            int amplitude=(dbm+130)*3;
            work->bins[i]=(uint8_t)(amplitude<0?0:amplitude>255?255:amplitude);
        }
        head=(head+SCAN_ROWS-1u)%SCAN_ROWS;
        for(unsigned i=0;i<SCAN_BINS;i++)
            work->history[head*SCAN_BINS+i]=work->bins[i];
        flux_waterfall_t w=waterfall;
        w.head=(uint16_t)head;
        (void)flux_widget_spectrum(&flux_uv21_display,&flux_uv21_panel,sp,&spectrum);
        (void)flux_widget_waterfall(&flux_uv21_display,&flux_uv21_panel,wf,&w);
        const uint16_t accent=flux_display_color(&flux_uv21_display,FLUX_UI_ACCENT);
        const uint16_t bg=flux_display_color(&flux_uv21_display,FLUX_UI_BG);
        fill(0,(flux_rect_t){0,94,LCD_W,36},bg);
        unsigned remembered=0;
        for(unsigned k=0;k<SCAN_PEAK_SLOTS;k++) {
            const flux_surf_peak_t *p=&work->peaks[k];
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
#if FLUX_WITH_EXPLORE
    if(exploring){flux_ex_observer_init(&work->observer);explore_results(&work->explore);}
#endif
}

static int dashboard_decode(void *out,const uint8_t *b,unsigned n){
    return flux_binding_decode(out,b,n);
}
static __attribute__((noinline)) void uv21_inbox_draw(void){
    char hdr[]="INBOX 0/0 NEW0";
    hdr[6]=(char)('0'+(uv21_inbox_count?(uv21_inbox_sel+1u):0u));
    hdr[8]=(char)('0'+uv21_inbox_count);
    hdr[13]=(char)('0'+uv21_inbox_unread);
    app_begin(hdr);
    if(!uv21_inbox_count){
        app_row(28,16,"NO MESSAGES",FLUX_ROW_NORMAL);
    }else{
        for(unsigned i=0;i<uv21_inbox_count;i++){
            char row[26];
            row[0]=(uv21_inbox_read_mask&(1u<<i))?' ':'!';
            row[1]=' ';
            unsigned j=0;
            while(uv21_inbox_items[i][j]&&j<23u){row[2+j]=uv21_inbox_items[i][j];j++;}
            row[2+j]=0;
            app_row(20+i*18,16,row,i==uv21_inbox_sel?FLUX_ROW_SELECTED:FLUX_ROW_NORMAL);
        }
    }
    app_end("MENU ACK # DEL EXIT");
}
static __attribute__((noinline)) void dashboard_draw(const flux_binding_layout_t *layout,const flux_smart_scan_t *policy,uint32_t hz,unsigned id){
    if(uv21_inbox_view){uv21_inbox_draw();return;}
    flux_binding_data_t d={.hz=hz,.scan=policy,.valid=FLUX_BIND_HAVE_VFO};
    const flux_rf_t rf={0};
    flux_rx_health_t health=flux_uv21_health();
    d.rssi_dbm=(int16_t)flux_rf_rssi_dbm(&rf);
    d.valid|=FLUX_BIND_HAVE_RSSI;
    d.battery_bars=health.battery_bars;
    if(health.battery_valid)d.valid|=FLUX_BIND_HAVE_BATTERY;
    unsigned active=0;
    if(policy->count){
        d.valid|=FLUX_BIND_HAVE_SCAN;
        for(unsigned i=0;i<policy->count;i++)if(policy->channel[i].activity>=128)active++;
    }
    (void)flux_binding_draw(&flux_uv21_display,&flux_uv21_panel,layout,&d);
    con_puts("flux dashboard");con_kv_dec("id",id);
    con_kv_hex("hz",hz,8);con_kv_dec("scan",policy->count);
    con_kv_dec("active",active);con_kv_dec("providers",d.valid);
    con_kv_hex("rssi",(uint16_t)d.rssi_dbm,4);
    con_kv_dec("bat",d.battery_bars);con_nl();
}
static void dashboard_default(flux_binding_layout_t *l){
    l->n=5;l->id[0]=FLUX_BIND_VFO;l->id[1]=FLUX_BIND_SCAN;
    l->id[2]=FLUX_BIND_HEARD;l->id[3]=FLUX_BIND_STATIONS;l->id[4]=FLUX_BIND_INBOX;
    l->id[5]=0;
}
#if !FLUX_WITH_SURF || !FLUX_WITH_EXPLORE
static __attribute__((noinline)) int flux_uv21_launch_named_module(const char *prefix){
    const uint8_t *ids=0;const char *names=0;
    int n=flux_uv21_catalog_ids(&ids,&names);
    if(n<=0||!ids||!names)return 0;
    for(int i=0;i<n;i++){
        const char *s=names+(unsigned)i*FLUX_CATALOG_NAME;const char *p=prefix;
        while(*p){
            char a=*s++,b=*p++;
            if(a>='A'&&a<='Z')a=(char)(a-'A'+'a');
            if(a!=b)break;
        }
        if(!*p&&flux_uv21_catalog_request(ids[i])){
            catalog_resume_id=ids[i];
            return 1;
        }
    }
    return 0;
}
#endif
/* A bounded foreground app shell; SURF handles modules, RF monitoring and
 * power as usual when we leave. No TX, memory writes, or cross-app heap. */
__attribute__((noinline)) uint32_t flux_uv21_home(uint32_t hz) {
    if(!station_ready) {
        flux_vfo_init(&station_vfo,hz,146520000u);
        station_ready=1u;
    } else {
        (void)flux_vfo_adopt(&station_vfo,hz,uv21_rx_ranges,UV21_RX_N);
    }
    hz=flux_vfo_current(&station_vfo);
    const flux_rf_t rf={0};
    unsigned selected=FLUX_HOME_RX_STATUS;
    flux_app_id_t screen=FLUX_APP_HOME;
    flux_module_browser_t catalog={0};
    const uint8_t *catalog_ids=0;
    const char *catalog_names=0;
    int catalog_valid=0;
    union {
        flux_rx_mem_view_t mem;
        flux_station_snapshot_t snap;
        flux_theme_design_t pal;
        struct {
            flux_binding_layout_t dash;
            flux_smart_scan_t learned;
        } dw;
    } screen_u = {0};
#define memory_view (screen_u.mem)
#define snapshot    (screen_u.snap)
#define palette     (screen_u.pal)
#define dashboard   (screen_u.dw.dash)
#define learned     (screen_u.dw.learned)
    flux_uv21_object_t memory_object={0};
    unsigned memory_index=0;
    int memory_valid=0;
    unsigned snapshot_id=255u;
    unsigned palette_id=255u;
    unsigned dashboard_id=255u;
    unsigned setting_group_id=UV21_SETTINGS_ROOT;
    unsigned setting_row=0,setting_edit=0,setting_candidate=0;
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
    if(catalog_resume_id!=255u){
        unsigned id=catalog_resume_id;catalog_resume_id=255u;
        int n=flux_uv21_catalog_ids(&catalog_ids,&catalog_names);
        catalog_valid=n>=0;
        flux_module_browser_init(&catalog,n<0?0u:(unsigned)n,8);
        for(unsigned i=0;i<catalog.count;i++)
            if(catalog_ids[i]==id){catalog.selected=(uint8_t)i;break;}
        flux_module_browser_reveal(&catalog);
        catalog_feedback=flux_uv21_catalog_result()?1u:2u;
        screen=FLUX_APP_MODULES;
        catalog_draw(&catalog,catalog_ids,catalog_names,catalog_valid);
        con_puts("flux catalog resumed");con_kv_dec("result",catalog_feedback);
        con_kv_dec("id",flux_module_browser_id(&catalog,catalog_ids));con_nl();
    }
    uint32_t last_health=uptime_ticks();
    for(;;) { /* explicit EXIT/SURF; power switch still honored */
        surf_check_power_off();
        /* Arena data must be reacquired after an exclusive live session.
         * Keep scalar navigation, local decoded assets, VFO and audio mode. */
        flux_ui_foreground=1;
        int live_return=umod_service();
        flux_ui_foreground=0;
        if(live_return) {
            rx_audio_hush();
            flux_uv21_live_session(hz);
            flux_rf_tune_rx(&rf,hz,FLUX_RF_WIDE);
            rx_audio_rearm();
            dbm=flux_rf_rssi_dbm(&rf);
            last_sample=uptime_ticks();
            light_at=last_sample;
            gpio_set(LCD_BL,1);
            surf_note_activity();
            if(screen==FLUX_APP_MODULES){
                unsigned old_selected=catalog.selected;
                int n=flux_uv21_catalog_ids(&catalog_ids,&catalog_names);
                catalog_valid=n>=0;
                flux_module_browser_init(&catalog,n<0?0u:(unsigned)n,8);
                if(old_selected<catalog.count)catalog.selected=(uint8_t)old_selected;
                flux_module_browser_reveal(&catalog);
            }
            con_puts("flux live resumed");con_kv_dec("screen",screen);
            con_kv_hex("hz",hz,8);con_kv_dec("audio",rx_audio_mode);con_nl();
        }
        /* Complete Designer UART palettes take effect on the radio without
         * an extra key press. Redraw from the foreground (never ISR/USART),
         * at most once per accepted palette update. */
        if(live_return||flux_ui_snapshot||last_theme_generation!=flux_theme_generation()) {
            if(flux_ui_snapshot)ui_capture_begin();
            last_theme_generation=flux_theme_generation();
            if(screen==FLUX_APP_HOME)home_draw(&station_vfo,dbm,selected);
            else if(screen==FLUX_APP_LAUNCHER)launcher_draw(selected);
            else if(screen==FLUX_APP_RX_STATUS)rx_status_draw(hz,dbm);
            else if(screen==FLUX_APP_INFO)info_draw();
            else if(screen==FLUX_APP_MODULES)catalog_draw(&catalog,catalog_ids,catalog_names,catalog_valid);
            else if(screen==FLUX_APP_SETTINGS)settings_draw(setting_group_id,setting_row,setting_edit,setting_candidate);
            else if(screen==FLUX_APP_MEMORIES)memory_draw(&memory_view,memory_index,memory_valid);
            else if(screen==FLUX_APP_SNAPSHOT)snapshot_draw(&snapshot,snapshot_id);
            else if(screen==FLUX_APP_PALETTE)palette_draw(&palette,palette_id);
            else if(screen==FLUX_APP_DASHBOARD)dashboard_draw(&dashboard,&learned,hz,dashboard_id);
            if(flux_ui_snapshot){ui_capture_end();flux_ui_snapshot=0;}
        }
        keys_poll();
        if(screen==FLUX_APP_HOME){
            if(flux_uv21_ptt_held()){
                if(!flux_uv21_txdog_armed()){
                    rx_audio_hush();
                    if(flux_uv21_tx_begin(hz)){
                        text_draw(96,4,"TX",flux_display_color(&flux_uv21_display,FLUX_UI_WARNING),
                                  flux_display_color(&flux_uv21_display,FLUX_UI_SELECTED_BG),1);
                    }
                }
            }else if(flux_uv21_txdog_armed()){
                flux_uv21_tx_end(hz);
                rx_audio_rearm();
                home_draw(&station_vfo,dbm,selected);
            }
        }else if(flux_uv21_txdog_armed()){
            flux_uv21_tx_end(hz);
            rx_audio_rearm();
        }
        key_event_t key;
        while(keys_pop(&key)) {
            surf_note_activity();
            light_at=uptime_ticks();
            gpio_set(LCD_BL,1);
            if(screen==FLUX_APP_HOME && key.kind==KEV_LONG && key.key==K_0){
                flux_standby_view_t sv;
                flux_standby_view(&station_vfo,&sv);
                if(sv.editing){
                    flux_key_event_t esc={FLUX_KEY_EXIT,FLUX_KEY_PRESS};
                    (void)flux_vfo_key(&station_vfo,esc,uv21_rx_ranges,UV21_RX_N);
                }
                widget_pane_mode=(uint8_t)((widget_pane_mode+1u)%4u);
                widget_last_dbm=dbm;
                home_vfo_draw(&station_vfo);
                con_puts("flux widget");con_kv_dec("mode",widget_pane_mode);con_nl();
                continue;
            }
            flux_key_event_t e=portable_key(key);
            if(e.kind!=FLUX_KEY_PRESS && e.kind!=FLUX_KEY_REPEAT)continue;
            if(screen==FLUX_APP_HOME) {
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
            flux_app_id_t requested=flux_app_info_target(screen,e);
            const int entry=screen==FLUX_APP_LAUNCHER||screen==FLUX_APP_INFO;
            if(screen==FLUX_APP_LAUNCHER){
                const unsigned was=selected;
                unsigned n=uv21_launcher_count();
                unsigned action=FLUX_LAUNCH_NONE;
                if(n&&(e.kind==FLUX_KEY_PRESS||e.kind==FLUX_KEY_REPEAT)){
                    if(e.key==FLUX_KEY_UP||e.key==FLUX_KEY_DOWN){
                        selected=(selected+(e.key==FLUX_KEY_UP?n-1u:1u))%n;
                        action=FLUX_LAUNCH_MOVED;
                    }else if(e.kind==FLUX_KEY_PRESS&&e.key==FLUX_KEY_MENU)action=FLUX_LAUNCH_OPEN;
                    else if(e.kind==FLUX_KEY_PRESS&&e.key==FLUX_KEY_EXIT)action=FLUX_LAUNCH_BACK;
                }
                if(action==FLUX_LAUNCH_MOVED){
                    if(was/8u==selected/8u){
                        launcher_row_draw(was,selected);
                        launcher_row_draw(selected,selected);
                    }else launcher_draw(selected);
                    continue;
                }
                if(action==FLUX_LAUNCH_BACK){
                    screen=FLUX_APP_HOME;home_draw(&station_vfo,dbm,selected);continue;
                }
                if(action!=FLUX_LAUNCH_OPEN)continue;
                const flux_launcher_entry_t *item=uv21_launcher_at(selected);
                if(!item)continue;
                if(item->action==FLUX_LAUNCH_SURF){
#if FLUX_WITH_SURF
                    rx_audio_set_mode(RX_AUDIO_OFF);return hz;
#else
                    if(flux_uv21_launch_named_module("surf")){rx_audio_set_mode(RX_AUDIO_OFF);return hz;}
                    con_puts("flux surf module missing");con_nl();continue;
#endif
                }
                if(item->action==FLUX_LAUNCH_AUDIO){
                    rx_audio_set_mode((uint8_t)((rx_audio_mode+1u)%3u));
                    launcher_draw(selected);
                    con_puts("flux rx audio");
                    con_kv_dec("monitor",(uint32_t)uv21_rx_monitor_enabled());
                    con_kv_dec("mode",rx_audio_mode);con_nl();continue;
                }
                if(item->action==FLUX_LAUNCH_THEME){
                    (void)flux_theme_select(flux_theme_custom_active()?0u:
                        (flux_theme_current()+1u)%FLUX_THEME_COUNT);
                    launcher_draw(selected);
                    con_puts("flux theme");con_kv_dec("id",flux_theme_current());con_nl();continue;
                }
                if(item->action==FLUX_LAUNCH_LIGHT){
                    surf_backlight_time=surf_backlight_time==12u?0u:
                        surf_backlight_time==0u?6u:
                        surf_backlight_time==6u?24u:12u;
                    surf_note_activity();gpio_set(LCD_BL,1);
                    launcher_draw(selected);
                    con_puts("flux backlight");con_kv_dec("seconds",surf_backlight_time*5u);con_nl();
                    continue;
                }
                if(item->action==FLUX_LAUNCH_RX_STATUS){
                    screen=FLUX_APP_RX_STATUS;
                    flux_scan_t scan;
                    if(flux_scan_init(&scan,hz,1,1,3000,FLUX_RF_WIDE)&&
                       flux_scan_step(&scan,&rf,&dbm)){
                        rx_status_draw(hz,dbm);
                        con_puts("flux status");con_kv_hex("hz",hz,8);
                        con_kv_hex("dbm",(uint32_t)dbm&0xffffu,4);con_nl();
                    }else{screen=FLUX_APP_LAUNCHER;launcher_draw(selected);}
                    continue;
                }
                if(item->action==FLUX_LAUNCH_SPECTRUM){
                    rx_audio_hush();flux_uv21_spectrum(hz,0);rx_audio_rearm();
                    launcher_draw(selected);continue;
                }
                if(item->action==FLUX_LAUNCH_INFO){
                    screen=FLUX_APP_INFO;info_draw();
                    con_puts("flux device");con_nl();continue;
                }
                requested=flux_launcher_target(item->action);
            }
            if((requested==FLUX_APP_EXPLORE_BANDS||requested==FLUX_APP_SMART_SCAN)&&entry){
#if FLUX_WITH_EXPLORE
                int smart=requested==FLUX_APP_SMART_SCAN;
                rx_audio_hush();
                if(band_workspace_prepare(smart,&learned)){
                    flux_uv21_explore_bands(hz,smart,&learned);
                    explore_results(&((flux_spectrum_workspace_t *)(void *)arena)->explore);
                }
                rx_audio_rearm();
                if(screen==FLUX_APP_INFO)info_draw();else launcher_draw(selected);
#else
                if(flux_uv21_launch_named_module("explore")){rx_audio_set_mode(RX_AUDIO_OFF);return hz;}
                con_puts("flux explore module missing");con_nl();
#endif
                continue;
            }
            if(requested==FLUX_APP_EXPLORE&&entry){
#if FLUX_WITH_EXPLORE
                rx_audio_hush();flux_uv21_spectrum(hz,1);rx_audio_rearm();
                if(screen==FLUX_APP_INFO)info_draw();else launcher_draw(selected);
#else
                if(flux_uv21_launch_named_module("explore")){rx_audio_set_mode(RX_AUDIO_OFF);return hz;}
                con_puts("flux explore module missing");con_nl();
#endif
                continue;
            }
            if(screen==FLUX_APP_DASHBOARD){
                if(e.key==FLUX_KEY_EXIT){
                    if(uv21_inbox_view){uv21_inbox_view=0;dashboard_draw(&dashboard,&learned,hz,dashboard_id);continue;}
                    screen=flux_app_parent(screen);launcher_draw(selected);continue;
                }
                if(e.key==FLUX_KEY_MENU){
                    if(!uv21_inbox_view){uv21_inbox_view=1;}
                    else if(uv21_inbox_count){
                        uv21_inbox_read_mask|=(uint8_t)(1u<<uv21_inbox_sel);
                        unsigned u=0;
                        for(unsigned i=0;i<uv21_inbox_count;i++)if(!(uv21_inbox_read_mask&(1u<<i)))u++;
                        uv21_inbox_unread=(uint8_t)u;
                    }
                    dashboard_draw(&dashboard,&learned,hz,dashboard_id);
                    continue;
                }
                if(uv21_inbox_view&&e.key=='#'&&uv21_inbox_count){
                    for(unsigned i=uv21_inbox_sel;i+1u<uv21_inbox_count;i++){
                        for(unsigned j=0;j<24u;j++)uv21_inbox_items[i][j]=uv21_inbox_items[i+1u][j];
                    }
                    uv21_inbox_count--;
                    if(uv21_inbox_sel>=uv21_inbox_count&&uv21_inbox_sel>0u)uv21_inbox_sel--;
                    unsigned u=0;
                    for(unsigned i=0;i<uv21_inbox_count;i++)if(!(uv21_inbox_read_mask&(1u<<i)))u++;
                    uv21_inbox_unread=(uint8_t)u;
                    dashboard_draw(&dashboard,&learned,hz,dashboard_id);
                    continue;
                }
                if(e.key==FLUX_KEY_UP||e.key==FLUX_KEY_DOWN){
                    if(uv21_inbox_view&&uv21_inbox_count){
                        uv21_inbox_sel=(uint8_t)((uv21_inbox_sel+(e.key==FLUX_KEY_UP?uv21_inbox_count-1u:1u))%uv21_inbox_count);
                    }else{
                        dashboard_id=flux_uv21_asset_next(dashboard_id,e.key==FLUX_KEY_UP?-1:1,
                                         FLUX_BIND_BYTES,dashboard_decode,&dashboard);
                        if(dashboard_id==255u)dashboard_default(&dashboard);
                    }
                    dashboard_draw(&dashboard,&learned,hz,dashboard_id);
                }
                continue;
            }
            if(requested==FLUX_APP_DASHBOARD&&entry){
                dashboard_id=flux_uv21_asset_next(255u,1,FLUX_BIND_BYTES,dashboard_decode,&dashboard);
                if(dashboard_id==255u)dashboard_default(&dashboard);
                screen=FLUX_APP_DASHBOARD;
                dashboard_draw(&dashboard,&learned,hz,dashboard_id);
                continue;
            }
            if(screen==FLUX_APP_PALETTE){
                if(e.key==FLUX_KEY_EXIT){screen=flux_app_parent(screen);launcher_draw(selected);continue;}
                if(e.key==FLUX_KEY_UP||e.key==FLUX_KEY_DOWN){
                    palette_id=flux_uv21_palette_next(palette_id,e.key==FLUX_KEY_UP?-1:1,&palette);
                    palette_draw(&palette,palette_id);
                    con_puts("flux palette selected");con_kv_dec("id",palette_id);con_nl();
                }else if(palette_id<255u&&e.key==FLUX_KEY_MENU&&e.kind==FLUX_KEY_PRESS&&
                   flux_theme_custom_set(palette.colors)){
                    home_layout=palette.layout;
                    screen=FLUX_APP_HOME;home_draw(&station_vfo,dbm,selected);
                    con_puts("flux palette applied");con_nl();
                }
                continue;
            }
            if(requested==FLUX_APP_PALETTE&&entry){
                palette_id=flux_uv21_palette_next(255u,1,&palette);
                screen=FLUX_APP_PALETTE;palette_draw(&palette,palette_id);
                con_puts("flux palette");con_kv_dec("valid",palette_id<255u);con_kv_dec("id",palette_id);con_nl();
                continue;
            }
            if(screen==FLUX_APP_SNAPSHOT){
                if(e.key==FLUX_KEY_EXIT){screen=flux_app_parent(screen);launcher_draw(selected);continue;}
                if(e.key==FLUX_KEY_UP||e.key==FLUX_KEY_DOWN){
                    snapshot_id=flux_uv21_asset_next(snapshot_id,e.key==FLUX_KEY_UP?-1:1,
                                            FLUX_STATION_BYTES,snapshot_decode,&snapshot);
                    snapshot_draw(&snapshot,snapshot_id);
                    con_puts("flux snapshot selected");con_kv_dec("id",snapshot_id);con_nl();
                }else if(snapshot_id<255u&&e.key==FLUX_KEY_MENU&&e.kind==FLUX_KEY_PRESS&&
                   !flux_station_apply_vfo(&station_vfo,&snapshot,uv21_rx_ranges,UV21_RX_N)){
                    hz=flux_vfo_current(&station_vfo);
                    if(snapshot.light_seconds!=FLUX_STATION_LIGHT_UNSET)
                        surf_backlight_time=snapshot.light_seconds/5u;
                    rx_audio_hush();flux_rf_tune_rx(&rf,hz,FLUX_RF_WIDE);rx_audio_rearm();
                    dbm=flux_rf_rssi_dbm(&rf);last_sample=uptime_ticks();
                    screen=FLUX_APP_HOME;home_draw(&station_vfo,dbm,selected);
                    con_puts("flux snapshot applied");con_kv_dec("slot",station_vfo.active);
                    con_kv_hex("hz",hz,8);con_kv_dec("step",flux_vfo_step_hz(&station_vfo));
                    con_kv_dec("light",surf_backlight_time*5u);con_nl();
                }
                continue;
            }
            if(requested==FLUX_APP_SNAPSHOT&&entry){
                snapshot_id=flux_uv21_asset_next(255u,1,FLUX_STATION_BYTES,snapshot_decode,&snapshot);
                screen=FLUX_APP_SNAPSHOT;snapshot_draw(&snapshot,snapshot_id);
                con_puts("flux snapshot");con_kv_dec("valid",snapshot_id<255u);con_kv_dec("id",snapshot_id);con_nl();
                continue;
            }
            if(screen==FLUX_APP_MEMORIES){
                if(e.key==FLUX_KEY_EXIT){screen=flux_app_parent(screen);launcher_draw(selected);continue;}
                if(e.key==FLUX_KEY_BAND || e.key=='#'){
                    uv21_mem_group_select((uint8_t)((uv21_mem_group+1u)%uv21_mem_group_count));
                    memory_draw(&memory_view,memory_index,memory_valid);
                    continue;
                }
                if(!memory_valid||!memory_view.count)continue;
                if(e.key==FLUX_KEY_UP||e.key==FLUX_KEY_DOWN){
                    unsigned n=memory_view.count;
                    for(unsigned k=0;k<n;k++){
                        memory_index=(memory_index+(e.key==FLUX_KEY_UP?n-1u:1u))%n;
                        if(uv21_mem_slot_in_group(memory_index))break;
                    }
                    memory_draw(&memory_view,memory_index,memory_valid);
                    con_puts("flux memory selected");con_kv_dec("index",memory_index);con_nl();
                }else if(e.key==FLUX_KEY_MENU&&e.kind==FLUX_KEY_PRESS){
                    flux_rx_memory_t m;
                    if(!flux_rx_mem_get(&memory_view,memory_index,&m,uv21_rx_ranges,UV21_RX_N)&&
                       flux_vfo_adopt(&station_vfo,m.hz,uv21_rx_ranges,UV21_RX_N)){
                        hz=flux_vfo_current(&station_vfo);
                        rx_audio_hush();
                        flux_rf_tune_rx(&rf,hz,FLUX_RF_WIDE);
                        rx_audio_rearm();
                        dbm=flux_rf_rssi_dbm(&rf);last_sample=uptime_ticks();
                        screen=FLUX_APP_HOME;home_draw(&station_vfo,dbm,selected);
                        con_puts("flux memory recall");con_kv_dec("index",m.source_index);
                        con_kv_dec("slot",station_vfo.active);con_kv_hex("hz",hz,8);con_nl();
                    }
                }
                continue;
            }
            if(requested==FLUX_APP_MEMORIES&&entry){
                memory_index=0;memory_valid=0;
                uv21_mem_groups_load();
                int found=flux_uv21_object_find(&memory_object,"FRM1");
                if(found==1)
                    memory_valid=!flux_rx_mem_open(&memory_view,flux_uv21_object_read,&memory_object,
                          memory_object.len,uv21_rx_ranges,UV21_RX_N);
                if(!memory_valid)memory_view.count=0;
                screen=FLUX_APP_MEMORIES;memory_draw(&memory_view,memory_index,memory_valid);
                con_puts("flux memories");con_kv_dec("valid",memory_valid);
                con_kv_dec("count",memory_view.count);con_nl();continue;
            }
            if(screen==FLUX_APP_SETTINGS){
                if(setting_group_id==UV21_SETTINGS_ROOT){
                    if(e.key==FLUX_KEY_EXIT&&e.kind==FLUX_KEY_PRESS){
                        screen=flux_app_parent(screen);launcher_draw(selected);continue;
                    }
                    if(e.key==FLUX_KEY_MENU&&e.kind==FLUX_KEY_PRESS){
                        setting_group_id=setting_row;setting_row=0;
                        con_puts("flux settings group");con_kv_dec("id",settings_groups[setting_group_id]);con_nl();
                    }else if(e.key==FLUX_KEY_UP||e.key==FLUX_KEY_DOWN){
                        unsigned n=UV21_SETTINGS_GROUPS;
                        setting_row=(setting_row+(e.key==FLUX_KEY_UP?n-1u:1u))%n;
                    }else continue;
                    settings_draw(setting_group_id,setting_row,0,0);continue;
                }
                unsigned id=settings_id(setting_group_id,setting_row);
                unsigned key=e.key==FLUX_KEY_UP?FLUX_MENU_UP:e.key==FLUX_KEY_DOWN?FLUX_MENU_DOWN:
                    e.key==FLUX_KEY_MENU?FLUX_MENU_SELECT:e.key==FLUX_KEY_EXIT?FLUX_MENU_EXIT:
                    e.key=='0'?FLUX_MENU_ZERO:FLUX_MENU_OTHER;
                unsigned action=flux_menu_action(id,setting_edit,key,
                    e.kind==FLUX_KEY_REPEAT?FLUX_MENU_REPEAT:FLUX_MENU_SINGLE);
                if(action==FLUX_MENU_PARENT){
                    setting_row=setting_group_id;setting_group_id=UV21_SETTINGS_ROOT;
                    settings_draw(setting_group_id,setting_row,0,0);continue;
                }
                if(action==FLUX_MENU_PREV||action==FLUX_MENU_NEXT){
                    unsigned n=UV21_SETTINGS_ROWS;
                    setting_row=(setting_row+(action==FLUX_MENU_PREV?n-1u:1u))%n;
                }
                else if(action==FLUX_MENU_BEGIN){setting_edit=1;setting_candidate=settings_value(id);}
                else if(action==FLUX_MENU_CANCEL)setting_edit=0;
                else if(action==FLUX_MENU_ADJUST_UP||action==FLUX_MENU_ADJUST_DOWN){
                    unsigned n=settings_count(id);
                    setting_candidate=(setting_candidate+(action==FLUX_MENU_ADJUST_UP?1u:n-1u))%n;
                }else if(action==FLUX_MENU_FLOOR)setting_candidate=0;
                else if(action==FLUX_MENU_COMMIT){
                    settings_apply(id,setting_candidate);
                    setting_edit=0;
                    con_puts("flux setting");con_kv_dec("id",id);
                    con_kv_dec("value",setting_candidate);con_nl();
                }else continue;
                settings_draw(setting_group_id,setting_row,setting_edit,setting_candidate);
                continue;
            }
            if(requested==FLUX_APP_SETTINGS&&entry){
                screen=FLUX_APP_SETTINGS;setting_group_id=UV21_SETTINGS_ROOT;
                setting_row=setting_edit=setting_candidate=0;
                settings_draw(setting_group_id,setting_row,setting_edit,setting_candidate);
                con_puts("flux settings");con_nl();continue;
            }
            if(screen==FLUX_APP_MODULES){
                if(e.key==FLUX_KEY_EXIT){
                    screen=flux_app_parent(screen);launcher_draw(selected);
                    con_puts("flux catalog exit");con_nl();
                }else if(e.key==FLUX_KEY_MENU){
                    unsigned id=flux_module_browser_launch(&catalog,catalog_ids,e);
                    if(catalog_valid && id!=255u && flux_uv21_catalog_request(id)){
                        catalog_resume_id=(uint8_t)id;
                        rx_audio_set_mode(RX_AUDIO_OFF);
                        return hz; /* no arena pointers survive this return */
                    }
                }else if(flux_module_browser_key(&catalog,e.key)){
                    catalog_feedback=0;
                    catalog_draw(&catalog,catalog_ids,catalog_names,catalog_valid);
                    con_puts("flux catalog selected");
                    con_kv_dec("id",flux_module_browser_id(&catalog,catalog_ids));con_nl();
                }
                continue;
            }
            if(requested==FLUX_APP_MODULES&&entry){
                catalog_feedback=0;
                int n=flux_uv21_catalog_ids(&catalog_ids,&catalog_names);
                catalog_valid=n>=0;
                flux_module_browser_init(&catalog,n<0?0u:(unsigned)n,8);
                screen=FLUX_APP_MODULES;catalog_draw(&catalog,catalog_ids,catalog_names,catalog_valid);
                con_puts("flux catalog");con_kv_dec("valid",catalog_valid);
                con_kv_dec("count",catalog.count);con_nl();
                continue;
            }
            if(e.key==FLUX_KEY_EXIT){
                screen=flux_app_parent(screen);
                if(screen==FLUX_APP_LEAVE){
#if FLUX_WITH_SURF
                    rx_audio_set_mode(RX_AUDIO_OFF);return hz;
#else
                    if(flux_uv21_launch_named_module("surf")){rx_audio_set_mode(RX_AUDIO_OFF);return hz;}
                    screen=FLUX_APP_HOME;home_draw(&station_vfo,dbm,selected);continue;
#endif
                }
                if(screen==FLUX_APP_LAUNCHER)launcher_draw(selected);
                else home_draw(&station_vfo,dbm,selected);
            }else if(screen==FLUX_APP_HOME&&e.key==FLUX_KEY_MENU&&e.kind==FLUX_KEY_PRESS){
                screen=FLUX_APP_LAUNCHER;
                launcher_draw(selected);
                con_puts("flux launcher");con_nl();
            }

        }
        const uint32_t now=uptime_ticks();
        if((uint32_t)(now-last_health)>=30000u) {
            last_health=now;
            if(screen==FLUX_APP_HOME)home_battery();
            if(screen==FLUX_APP_DASHBOARD)dashboard_draw(&dashboard,&learned,hz,dashboard_id);
            health_log();
        }
        if(screen==FLUX_APP_RX_STATUS && (uint32_t)(now-last_sample)>=4000u) {
            last_sample=now;
            int next=flux_rf_rssi_dbm(&rf);
            rx_audio_sample(next);
            if(next!=dbm) {dbm=next;rx_status_draw(hz,dbm);}
        }
        if(screen==FLUX_APP_HOME && (uint32_t)(now-last_sample)>=3000u) {
            last_sample=now;
            int next=flux_rf_rssi_dbm(&rf);
            rx_audio_sample(next);
            if(next!=dbm) {
                dbm=next;widget_last_dbm=dbm;
                home_signal(dbm);
                if(widget_pane_mode==2u)widget_pane_draw(dbm);
            }
        }
        if(flux_app_background_rx(screen) && (uint32_t)(now-last_sample)>=3000u) {
            last_sample=now;
            rx_audio_sample(flux_rf_rssi_dbm(&rf));
        }
        /* The Flux foreground screen obeys the same configurable inactivity
         * timer as SURF. Never modify the factory SPI settings record. */
        if(surf_backlight_time && (uint32_t)(now-light_at)>=
           surf_backlight_time*50000u)gpio_set(LCD_BL,0);
        delay_ms(10);
    }
#undef memory_view
#undef snapshot
#undef palette
#undef dashboard
#undef learned
}

/* Backwards-compatible callable one-shot diagnostic, now routed through
 * the home app by the host's long-0 action. */
void flux_uv21_status(uint32_t hz) {
    (void)flux_uv21_home(hz);
}
