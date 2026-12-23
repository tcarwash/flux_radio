/* SPDX-License-Identifier: MIT */
#include "flux_widgets.h"
#ifdef FLUX_ENABLE_RGB565_THEMES
#include "flux_theme.h"
#endif

static int ready(const flux_display_caps_t *c, const flux_display_ops_t *o, flux_rect_t *r) {
    return o && o->fill && flux_display_clip(c,r);
}

uint8_t flux_font_scale(const flux_display_caps_t *c, flux_rect_t r, const char *s, uint8_t max) {
    if (!s || !max || !flux_display_clip(c,&r)) return 0;
    uint32_t n = 0;
    /* Bound the scan to the number of cells which can actually fit. */
    uint32_t cols = r.w / c->cell_w;
    while (n <= cols && s[n]) ++n;
    if (!n || n > cols) return 0;
    uint32_t a = cols/n, b = r.h/c->cell_h;
    if (a > b) a=b;
    return (uint8_t)(a > max ? max : a);
}

/* Compute half-open source intervals, with nearest-neighbour expansion and
 * max-pool reduction. All products of two uint16_t fit in uint32_t. */
static uint8_t peak(const uint8_t *bins, uint16_t count, unsigned x, unsigned width) {
    uint32_t a=(uint32_t)x*count/width;
    uint32_t b=(uint32_t)(x+1)*count/width;
    if (b <= a) b=a+1;
    uint8_t p=0;
    for (;a<b;++a) if (bins[a]>p) p=bins[a];
    return p;
}

uint16_t flux_waterfall_color(const flux_display_caps_t *c, uint8_t v) {
    /* A low-to-high intensity palette, not a calibrated power scale. */
#ifndef FLUX_ENABLE_RGB565_THEMES
    static const uint16_t colors[16] = {
        0x08c4,0x10e7,0x192c,0x1951,0x2175,0x2297,0x2397,0x2c76,
        0x35b4,0x46b0,0x67a8,0x9fa5,0xcfa4,0xfec4,0xfdc6,0xffff
    };
#endif
    if (!flux_display_valid(c)) return 0;
    if (c->format==FLUX_PIXEL_MONO1) return v>=128;
    if (c->format==FLUX_PIXEL_GRAY4) return v>>4;
#ifdef FLUX_ENABLE_RGB565_THEMES
    return flux_theme_waterfall(v);
#else
    return colors[v>>4];
#endif
}

int flux_widget_meter(const flux_display_caps_t *c, const flux_display_ops_t *o,
                      flux_rect_t r, uint8_t level) {
    if (!ready(c,o,&r)) return 0;
    uint16_t bg=flux_display_color(c,FLUX_UI_BG), fg=flux_display_color(c,FLUX_UI_ACCENT);
    o->fill(o->ctx,r,bg);
    uint16_t w=(uint32_t)r.w*level/255;
    if (w) o->fill(o->ctx,(flux_rect_t){r.x,r.y,w,r.h},fg);
    return 1;
}

int flux_widget_spectrum(const flux_display_caps_t *c, const flux_display_ops_t *o,
                         flux_rect_t r, const flux_spectrum_t *s) {
    if (!s || !s->bins || !s->count || !ready(c,o,&r)) return 0;
    o->fill(o->ctx,r,flux_display_color(c,FLUX_UI_BG));
    uint16_t fg=flux_display_color(c,FLUX_UI_ACCENT);
    for (unsigned x=0;x<r.w;++x) {
        uint8_t p=peak(s->bins,s->count,x,r.w);
        uint16_t h=(uint32_t)(r.h-1)*p/255+1;
        /* Plot the amplitude trace; floor is one pixel above the bottom. */
        o->fill(o->ctx,(flux_rect_t){r.x+x,r.y+r.h-h,1,1},fg);
    }
    return 1;
}

static int valid_wf(const flux_waterfall_t *w) {
    return w && w->data && w->bins && w->rows && w->head<w->rows &&
           w->stride>=w->bins && (uint32_t)(w->rows-1)*w->stride+w->bins<=w->bytes;
}
int flux_widget_waterfall(const flux_display_caps_t *c, const flux_display_ops_t *o,
                          flux_rect_t r, const flux_waterfall_t *w) {
    if (!valid_wf(w) || !ready(c,o,&r)) return 0;
    o->fill(o->ctx,r,flux_display_color(c,FLUX_UI_BG));
    unsigned rows=w->rows<r.h?w->rows:r.h;
    for (unsigned y=0;y<rows;++y) {
        unsigned i=((uint32_t)w->head+y)%w->rows;
        const uint8_t *src=w->data+(uint32_t)i*w->stride;
        unsigned start=0;
        uint16_t last=flux_waterfall_color(c,peak(src,w->bins,0,r.w));
        /* Coalesce adjacent same-palette pixels into horizontal runs. */
        for (unsigned x=1;x<=r.w;++x) {
            uint16_t col=x==r.w ? last : flux_waterfall_color(c,peak(src,w->bins,x,r.w));
            if (x==r.w || col!=last) {
                o->fill(o->ctx,(flux_rect_t){r.x+start,r.y+y,x-start,1},last);
                start=x; last=col;
            }
        }
    }
    return 1;
}

int flux_signal_layout(const flux_display_caps_t *c, flux_signal_layout_t *out) {
    flux_layout_t l;
    if (!out || !flux_display_layout(c,&l)) return 0;
    *out=(flux_signal_layout_t){0};
    if (l.detail.h<c->cell_h) return 1;
    /* Reserve a line of text, then a thin meter. */
    unsigned free=l.detail.h-c->cell_h;
    unsigned meter=free>=3 ? 3 : free;
    if (meter) out->meter=(flux_rect_t){0,l.detail.y+c->cell_h,c->width,meter};
    free-=meter;
    if (free>=12) {
        unsigned h=free/2;
        out->spectrum=(flux_rect_t){0,l.detail.y+c->cell_h+meter,c->width,h};
        out->waterfall=(flux_rect_t){0,out->spectrum.y+h,c->width,free-h};
    }
    return 1;
}

static void label(const flux_display_caps_t *c,const flux_display_ops_t *o,
                  flux_scaled_text_fn scaled,flux_rect_t r,const char *s,
                  flux_color_role_t fg,flux_color_role_t bg,uint8_t max) {
    uint8_t scale=flux_font_scale(c,r,s,max);
    if (scaled && scale>1) scaled(o->ctx,r,s,flux_display_color(c,fg),flux_display_color(c,bg),scale);
    else flux_display_text(c,o,r,s,fg,bg);
}

int flux_dashboard_draw(const flux_display_caps_t *c,const flux_display_ops_t *o,
                        flux_scaled_text_fn scaled,const flux_dashboard_t *d) {
    flux_layout_t l;
    flux_signal_layout_t sig;
    if (!d || !o || !o->fill || !o->text || !o->present ||
        !flux_display_layout(c,&l) || !flux_signal_layout(c,&sig)) return -1;
    const flux_status_view_t *v=&d->status;
    if (!v->header || !v->primary || !v->secondary || !v->detail || !v->footer ||
        v->active_secondary>1 || (unsigned)v->status_role>=FLUX_UI_ROLE_COUNT ||
        d->meter_valid>1 || (d->spectrum && (!d->spectrum->bins || !d->spectrum->count)) ||
        (d->waterfall && !valid_wf(d->waterfall))) return -1;
    o->fill(o->ctx,(flux_rect_t){0,0,c->width,c->height},flux_display_color(c,FLUX_UI_BG));
    label(c,o,scaled,l.header,v->header,v->status_role,FLUX_UI_BG,1);
    label(c,o,scaled,l.primary,v->primary,v->active_secondary?FLUX_UI_TEXT:FLUX_UI_SELECTED_TEXT,
          v->active_secondary?FLUX_UI_BG:FLUX_UI_SELECTED_BG,2);
    label(c,o,scaled,l.secondary,v->secondary,v->active_secondary?FLUX_UI_SELECTED_TEXT:FLUX_UI_TEXT,
          v->active_secondary?FLUX_UI_SELECTED_BG:FLUX_UI_BG,2);
    if (l.detail.h>=c->cell_h) {
        flux_rect_t r=l.detail; r.h=c->cell_h;
        label(c,o,scaled,r,v->detail,FLUX_UI_MUTED,FLUX_UI_BG,1);
    }
    if (d->meter_valid && sig.meter.h) flux_widget_meter(c,o,sig.meter,d->meter_level);
    if (d->spectrum && sig.spectrum.h) flux_widget_spectrum(c,o,sig.spectrum,d->spectrum);
    if (d->waterfall && sig.waterfall.h) flux_widget_waterfall(c,o,sig.waterfall,d->waterfall);
    label(c,o,scaled,l.footer,v->footer,FLUX_UI_TEXT,FLUX_UI_BG,1);
    return o->present(o->ctx);
}

int flux_scan_draw(const flux_display_caps_t *c,const flux_display_ops_t *o,
                   const flux_dashboard_t *d) {
    if (!d || !o || !o->fill || !o->text || !o->present ||
        !flux_display_valid(c) || c->height<4u*c->cell_h ||
        !d->status.header || !d->status.footer ||
        (unsigned)d->status.status_role>=FLUX_UI_ROLE_COUNT ||
        !d->spectrum || !d->spectrum->bins || !d->spectrum->count ||
        (d->waterfall && !valid_wf(d->waterfall))) return -1;
    uint16_t h=c->cell_h, body=c->height-2u*h;
    uint16_t top=d->waterfall?body/2:body;
    o->fill(o->ctx,(flux_rect_t){0,0,c->width,c->height},flux_display_color(c,FLUX_UI_BG));
    flux_display_text(c,o,(flux_rect_t){0,0,c->width,h},d->status.header,d->status.status_role,FLUX_UI_BG);
    flux_widget_spectrum(c,o,(flux_rect_t){0,h,c->width,top},d->spectrum);
    if (d->waterfall)
        flux_widget_waterfall(c,o,(flux_rect_t){0,h+top,c->width,body-top},d->waterfall);
    flux_display_text(c,o,(flux_rect_t){0,c->height-h,c->width,h},d->status.footer,FLUX_UI_TEXT,FLUX_UI_BG);
    return o->present(o->ctx);
}

int flux_widget_last_heard(const flux_display_caps_t*c,const flux_display_ops_t*o,
                          flux_rect_t r,const flux_presence_entry_t*e,uint32_t now){
    if(!o||!o->text||!flux_display_clip(c,&r)||r.h<c->cell_h)return 0;
    char label[15]="HEARD --";
    int valid=flux_presence_fresh(e,now)&&flux_presence_call_valid(e->call);
    if(valid){
        unsigned i=0;
        while(i<8&&e->call[i]){label[6+i]=(char)e->call[i];i++;}
        label[6+i]=0;
    }
    unsigned cols=r.w/c->cell_w;
    if(cols<8)return 0;
    /* Never truncate a station identifier into another apparent callsign. */
    unsigned n=0;while(label[n])n++;
    if(n>cols)return 0;
    return flux_display_text(c,o,r,label,valid?FLUX_UI_TEXT:FLUX_UI_MUTED,FLUX_UI_BG);
}
