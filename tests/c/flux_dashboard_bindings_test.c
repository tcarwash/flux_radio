#include "c/common/flux_dashboard_bindings.h"
#define CK(x) do{if(!(x))return __LINE__;}while(0)
typedef struct {unsigned w,h,draws,present,bad,heard,empty,scan,unread,station,rssi,bat,no_rssi,no_bat; } capture_t;
static int same(const char*a,const char*b){while(*a&&*a==*b){a++;b++;}return *a==*b;}
static void fill(void*ctx,flux_rect_t r,uint16_t color){
    capture_t*c=ctx;(void)color;
    if(!r.w||!r.h||r.x+r.w>c->w||r.y+r.h>c->h)c->bad++;
}
static void text(void*ctx,flux_rect_t r,const char*s,uint16_t fg,uint16_t bg){
    capture_t*c=ctx;(void)fg;fill(ctx,r,bg);c->draws++;
    unsigned len=0;while(s[len])len++;
    if(len*6u>r.w)c->bad++;
    if(same(s,"HEARD K7ABC"))c->heard++;
    if(same(s,"HEARD --"))c->empty++;
    if(same(s,"SCAN 1/3"))c->scan++;
    if(same(s,"INBOX 0"))c->unread++;
    if(same(s,"K7ABC 146.520 P"))c->station++;
    if(same(s,"RSSI -87 dBm"))c->rssi++;
    if(same(s,"BAT 0/4"))c->bat++;
    if(same(s,"RSSI --"))c->no_rssi++;
    if(same(s,"BAT --"))c->no_bat++;
}
static int present(void*ctx){((capture_t*)ctx)->present++;return 0;}
static void clear(void*p,unsigned n){volatile uint8_t*b=p;while(n--)*b++=0;}
int probe(void){
    flux_net_state_t net;flux_presence_t pr;
    flux_net_init(&net);flux_presence_init(&pr);
    flux_net_frame_t f;clear(&f,sizeof f);
    static const uint8_t a[8]="K7ABC",b[8]="W7XYZ",local[8]="AG7SU";
    for(unsigned i=0;i<8;i++)f.from[i]=a[i];
    f.kind=FLUX_NET_HELLO;f.session=1;f.seq=1;f.caps=3;
    CK(flux_net_accept(&net,&pr,&f,local,146520000,100)==FLUX_NET_HEARD);
    flux_station_browser_t browser;flux_station_browser_init(&browser);
    CK(flux_station_browser_refresh(&browser,&pr,&net,100));
    CK(browser.count==1&&browser.row[0].caps==3);
    for(unsigned i=0;i<8;i++)f.from[i]=b[i];
    CK(flux_net_accept(&net,&pr,&f,local,446000000,200)==FLUX_NET_HEARD);
    CK(flux_station_browser_refresh(&browser,&pr,&net,200));
    CK(browser.count==2&&browser.selected==1&&flux_net_equal(browser.row[1].call,a));
    CK(flux_station_browser_key(&browser,(flux_key_event_t){FLUX_KEY_REPEAT,FLUX_KEY_MENU})==FLUX_STATION_NONE);
    CK(flux_station_browser_key(&browser,(flux_key_event_t){FLUX_KEY_PRESS,FLUX_KEY_MENU})==FLUX_STATION_DETAILS);
    CK(flux_station_browser_key(&browser,(flux_key_event_t){FLUX_KEY_PRESS,FLUX_KEY_UP})==FLUX_STATION_NONE&&browser.selected==0);
    CK(flux_station_browser_key(&browser,(flux_key_event_t){FLUX_KEY_PRESS,FLUX_KEY_EXIT})==FLUX_STATION_EXIT);
    /* A packet on another frequency cannot inherit advertised capabilities. */
    CK(flux_presence_heard(&pr,a,145000000,210,FLUX_PRESENCE_PACKET)==FLUX_PRESENCE_NEW);
    CK(flux_station_browser_refresh(&browser,&pr,&net,210)&&browser.row[0].caps==0);
    for(unsigned i=0;i<8;i++)f.from[i]=a[i];
    f.session=2;
    CK(flux_net_accept(&net,&pr,&f,local,146520000,220)==FLUX_NET_HEARD);
    CK(flux_station_browser_refresh(&browser,&pr,&net,220));
    CK(browser.row[0].hz==146520000&&browser.row[0].caps==0); /* ambiguous session */
    flux_smart_scan_t scan;
    CK(flux_smart_init(&scan,3));
    for(unsigned i=0;i<8;i++)flux_smart_observe(&scan,0,FLUX_SMART_ACTIVE);
    flux_binding_layout_t layout,decoded;
    clear(&layout,sizeof layout);layout.n=5;
    layout.id[0]=FLUX_BIND_HEARD;layout.id[1]=FLUX_BIND_SCAN;layout.id[2]=FLUX_BIND_INBOX;
    layout.id[3]=FLUX_BIND_STATIONS;layout.id[4]=FLUX_BIND_VFO;
    uint8_t asset[16];CK(flux_binding_encode(asset,16,&layout));
    CK(flux_binding_decode(&decoded,asset,16)&&decoded.n==5);
    for(unsigned i=0;i<16;i++){
        asset[i]^=1;CK(!flux_binding_decode(&decoded,asset,16)&&decoded.n==5);asset[i]^=1;
    }
    asset[7]=asset[6];flux_put32(asset+12,flux_crc32(asset,12));
    CK(!flux_binding_decode(&decoded,asset,16));
    capture_t cap;clear(&cap,sizeof cap);cap.w=128;cap.h=64;
    flux_display_caps_t display;display.width=128;display.height=64;display.format=FLUX_PIXEL_MONO1;display.cell_w=6;display.cell_h=10;
    flux_display_ops_t ops;ops.ctx=&cap;ops.fill=fill;ops.text=text;ops.present=present;
    flux_binding_data_t d;d.stations=&pr;d.scan=&scan;d.hz=146520000;d.now=220;d.unread=0;d.valid=15;
    CK(flux_binding_draw(&display,&ops,&decoded,&d)==0);
    CK(cap.heard==1&&cap.scan==1&&cap.unread==1&&cap.present==1&&!cap.bad);
    cap.h=160;display.height=160;display.format=FLUX_PIXEL_RGB565;
    CK(flux_binding_draw(&display,&ops,&decoded,&d)==0&&cap.heard==2&&cap.present==2&&!cap.bad);
    d.valid=0;
    CK(flux_binding_draw(&display,&ops,&decoded,&d)==0&&cap.empty==1&&cap.unread==2&&!cap.bad);
    decoded.n=2;decoded.id[0]=FLUX_BIND_RSSI;decoded.id[1]=FLUX_BIND_BATTERY;
    CK(flux_binding_encode(asset,16,&decoded)&&flux_binding_decode(&layout,asset,16));
    d.valid=FLUX_BIND_HAVE_RSSI|FLUX_BIND_HAVE_BATTERY;d.rssi_dbm=-87;d.battery_bars=0;
    CK(flux_binding_draw(&display,&ops,&layout,&d)==0&&cap.rssi==1&&cap.bat==1);
    d.rssi_dbm=100;d.battery_bars=5;
    CK(flux_binding_draw(&display,&ops,&layout,&d)==0&&cap.no_rssi==1&&cap.no_bat==1);
    d.valid=0;d.rssi_dbm=-87;d.battery_bars=0;
    CK(flux_binding_draw(&display,&ops,&layout,&d)==0&&cap.no_rssi==2&&cap.no_bat==2&&!cap.bad);
    CK(flux_station_browser_draw(&display,&ops,&browser,220)==0&&cap.station==1&&!cap.bad);
    flux_presence_expire(&pr,220+FLUX_PRESENCE_TTL_MS);
    CK(flux_station_browser_refresh(&browser,&pr,&net,220+FLUX_PRESENCE_TTL_MS)&&browser.count==0);
    CK(flux_station_browser_key(&browser,(flux_key_event_t){FLUX_KEY_PRESS,FLUX_KEY_MENU})==FLUX_STATION_NONE);
    CK(flux_station_browser_draw(&display,&ops,&browser,220+FLUX_PRESENCE_TTL_MS)==0&&!cap.bad);
    return 0;
}
#ifdef BARE_METAL
/* Only the test runtime supplies compiler-generated bounded copy calls. */
void __aeabi_memcpy(void*d,const void*s,unsigned n){volatile uint8_t*a=d;const uint8_t*b=s;while(n--)*a++=*b++;}
void __aeabi_memcpy4(void*d,const void*s,unsigned n){__aeabi_memcpy(d,s,n);}
void __aeabi_memclr(void*d,unsigned n){clear(d,n);}
void __aeabi_memclr4(void*d,unsigned n){clear(d,n);}
#else
#include <stdio.h>
int main(void){int r=probe();if(r)printf("failed line %d\n",r);return !!r;}
#endif
