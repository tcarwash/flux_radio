#include "flux_dashboard_bindings.h"
/* Decimal with bounded output, division-free for Cortex-M0. */
static char* append(char*p,const char*s){while(*s)*p++=*s++;return p;}
static char* number(char*p,uint32_t n,unsigned min){
    static const uint32_t place[]={1000000000,100000000,10000000,1000000,100000,10000,1000,100,10,1};
    unsigned started=0;
    for(unsigned i=0;i<10;i++){
        unsigned v=0;
        while(n>=place[i]){n-=place[i];v++;}
        if(v||started||10-i<=min){*p++=(char)('0'+v);started=1;}
    }
    return p;
}
static char* mhz(char*p,uint32_t hz){
    char digits[10];
    char*end=number(digits,hz,7);
    char*point=end-6;
    for(char*q=digits;q<point;q++)*p++=*q;
    *p++='.';
    for(unsigned i=0;i<3;i++)*p++=point[i];
    return p;
}
static int fits(const flux_display_caps_t*c,const char*s){
    unsigned n=0;while(s[n])n++;
    return n*c->cell_w<=c->width;
}
int flux_binding_draw(const flux_display_caps_t*c,const flux_display_ops_t*o,
                      const flux_binding_layout_t*l,const flux_binding_data_t*d){
    if(!flux_display_valid(c)||!o||!o->fill||!o->text||!o->present||
       !flux_binding_valid(l)||!d||c->height<3u*c->cell_h||c->width<14u*c->cell_w)return -1;
    unsigned h=c->cell_h;
    if(!flux_screen_begin(c,o,h,"DASHBOARD"))return -1;
    unsigned y=h;
    for(unsigned i=0;i<l->n&&y+2u*h<=c->height;i++,y+=h){
        char line[24],*p=line;
        unsigned valid=0;
        switch(l->id[i]){
        case FLUX_BIND_HEARD:{
            p=append(p,"HEARD ");
#ifndef FLUX_BIND_RX_ONLY
            const flux_presence_entry_t*e=0;
            if((d->valid&FLUX_BIND_HAVE_STATIONS)&&d->stations)
                e=flux_presence_latest(d->stations,(d->valid&FLUX_BIND_HAVE_VFO)?d->hz:0,d->now);
            if(e&&flux_presence_call_valid(e->call)){
                for(unsigned k=0;k<8&&e->call[k];k++)*p++=(char)e->call[k];
                valid=1;
            }
#endif
            break;}
        case FLUX_BIND_STATIONS:{
            p=append(p,"STATIONS ");
#ifndef FLUX_BIND_RX_ONLY
            if((d->valid&FLUX_BIND_HAVE_STATIONS)&&d->stations){
                unsigned n=0;
                for(unsigned k=0;k<FLUX_PRESENCE_MAX;k++)if(flux_presence_fresh(&d->stations->entry[k],d->now))n++;
                p=number(p,n,1);valid=1;
            }
#endif
            break;}
        case FLUX_BIND_SCAN:
            p=append(p,"SCAN ");
            if((d->valid&FLUX_BIND_HAVE_SCAN)&&d->scan&&d->scan->count&&d->scan->count<=FLUX_SMART_MAX){
                unsigned active=0;
                for(unsigned k=0;k<d->scan->count;k++)if(d->scan->channel[k].activity>=128)active++;
                p=number(p,active,1);*p++='/';p=number(p,d->scan->count,1);valid=1;
            }
            break;
        case FLUX_BIND_INBOX:
            p=append(p,"INBOX ");
#ifndef FLUX_BIND_RX_ONLY
            if(d->valid&FLUX_BIND_HAVE_INBOX){p=number(p,d->unread,1);valid=1;}
#endif
            break;
        case FLUX_BIND_VFO:
            p=append(p,"RX ");
            if((d->valid&FLUX_BIND_HAVE_VFO)&&d->hz){p=mhz(p,d->hz);valid=1;}
            break;
        case FLUX_BIND_RSSI:
            p=append(p,"RSSI ");
            if((d->valid&FLUX_BIND_HAVE_RSSI)&&d->rssi_dbm>=-174&&d->rssi_dbm<=81){
                int level=d->rssi_dbm;
                if(level<0){*p++='-';level=-level;}
                p=number(p,(unsigned)level,1);p=append(p," dBm");valid=1;
            }
            break;
        case FLUX_BIND_BATTERY:
            p=append(p,"BAT ");
            if((d->valid&FLUX_BIND_HAVE_BATTERY)&&d->battery_bars<=4){
                *p++=(char)('0'+d->battery_bars);p=append(p,"/4");valid=1;
            }
            break;
        default:return -1;
        }
        if(!valid)p=append(p,"--");
        *p=0;
        if(!fits(c,line))return -1;
        flux_screen_row(c,o,y,h,line,valid?FLUX_ROW_NORMAL:FLUX_ROW_MUTED);
    }
    return flux_screen_end(c,o,h,"UP/DN LAYOUT EXIT");
}
int flux_station_browser_draw(const flux_display_caps_t*c,const flux_display_ops_t*o,
                              const flux_station_browser_t*b,uint32_t now){
    if(!flux_display_valid(c)||!o||!o->fill||!o->text||!o->present||!b||
       b->count>FLUX_PRESENCE_MAX||(b->count&&b->selected>=b->count)||
       c->width<20u*c->cell_w||c->height<4u*c->cell_h)return -1;
    unsigned h=c->cell_h,rows=0;
    for(unsigned y=h;y+2u*h<=c->height;y+=h)rows++;
    unsigned top=b->selected>=rows?b->selected-rows+1:0;
    flux_screen_begin(c,o,h,"STATIONS (HEARD)");
    if(!b->count)flux_screen_row(c,o,h,h,"NO RECENT STATION",FLUX_ROW_MUTED);
    for(unsigned i=top;i<b->count&&i-top<rows;i++){
        const flux_station_row_t*r=&b->row[i];
        char line[24],*p=line;
        if(now-r->heard_ms>=FLUX_PRESENCE_TTL_MS||!flux_presence_call_valid(r->call)){
            p=append(p,"EXPIRED");
        }else{
            for(unsigned k=0;k<8&&r->call[k];k++)*p++=(char)r->call[k];
            *p++=' ';p=mhz(p,r->hz);
            *p++=' ';*p++=r->source==FLUX_PRESENCE_REPEATER_ID?'R':r->source==FLUX_PRESENCE_FLUX_ID?'I':'P';
        }
        *p=0;
        if(!fits(c,line))return -1;
        flux_screen_row(c,o,h*(i-top+1),h,line,i==b->selected?FLUX_ROW_SELECTED:FLUX_ROW_NORMAL);
    }
    return flux_screen_end(c,o,h,"UP/DN MENU EXIT");
}
