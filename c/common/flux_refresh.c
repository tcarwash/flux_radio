/* SPDX-License-Identifier: MIT */
#include "flux_refresh.h"

uint32_t flux_tile_stride(const flux_display_caps_t *c) {
    if (!flux_display_valid(c)) return 0;
    switch(c->format) {
    case FLUX_PIXEL_MONO1: return ((uint32_t)c->width+7)/8;
    case FLUX_PIXEL_GRAY4: return ((uint32_t)c->width+1)/2;
    case FLUX_PIXEL_RGB565: return (uint32_t)c->width*2;
    default: return 0;
    }
}

uint32_t flux_tile_bytes(const flux_display_caps_t *c,uint16_t rows) {
    uint32_t stride=flux_tile_stride(c);
    if (!stride || !rows || rows>c->height || rows>UINT32_MAX/stride) return 0;
    return stride*rows;
}

int flux_tile_init(flux_tile_t *t,const flux_display_caps_t *c,flux_rect_t r,
                   uint8_t *data,uint32_t bytes) {
    if (!t || !data || !flux_display_valid(c) || r.x || r.w!=c->width ||
        !r.h || r.y>=c->height || r.h>c->height-r.y) return 0;
    uint32_t required=flux_tile_bytes(c,r.h);
    if (!required || bytes<required) return 0;
    t->caps=*c; t->region=r; t->data=data; t->stride=flux_tile_stride(c);
    /* A partially filled last byte must never expose old pixels. */
    for(uint32_t i=0;i<required;++i) data[i]=0;
    return 1;
}

static int color_ok(const flux_tile_t *t,uint16_t color) {
    return t && t->data && (t->caps.format==FLUX_PIXEL_RGB565 ||
        (t->caps.format==FLUX_PIXEL_MONO1 && color<=1) ||
        (t->caps.format==FLUX_PIXEL_GRAY4 && color<=15));
}
static void write_pixel(flux_tile_t *t,uint8_t *row,unsigned x,uint16_t color) {
    if(t->caps.format==FLUX_PIXEL_RGB565) {
        row[2u*x]=(uint8_t)color; row[2u*x+1]=(uint8_t)(color>>8);
    } else if(t->caps.format==FLUX_PIXEL_GRAY4) {
        unsigned shift=(x&1)?0:4;
        row[x/2]=(uint8_t)((row[x/2]&~(15u<<shift)) | (color<<shift));
    } else {
        unsigned mask=128u>>(x&7);
        row[x/8]=(uint8_t)((row[x/8]&~mask) | (color?mask:0));
    }
}
int flux_tile_pixel(flux_tile_t *t,uint16_t x,uint16_t y,uint16_t color) {
    if(!color_ok(t,color) || x>=t->region.w || y<t->region.y ||
       (uint32_t)y>= (uint32_t)t->region.y+t->region.h) return 0;
    write_pixel(t,t->data+(uint32_t)(y-t->region.y)*t->stride,x,color);
    return 1;
}
int flux_tile_fill(flux_tile_t *t,flux_rect_t r,uint16_t color) {
    if(!color_ok(t,color) || !flux_display_clip(&t->caps,&r)) return 0;
    unsigned y0=r.y>t->region.y?r.y:t->region.y;
    unsigned y1=(unsigned)r.y+r.h, end=(unsigned)t->region.y+t->region.h;
    if(y1>end) y1=end;
    if(y0>=y1) return 0;
    for(unsigned y=y0;y<y1;++y) {
        uint8_t *row=t->data+(uint32_t)(y-t->region.y)*t->stride;
        for(unsigned x=r.x;x<(unsigned)r.x+r.w;++x) write_pixel(t,row,x,color);
    }
    return 1;
}

int flux_refresh_init(flux_refresh_t *s,const flux_display_caps_t *c,uint16_t rows) {
    if(!s || !flux_display_valid(c) || !rows || rows>c->height || !flux_tile_bytes(c,rows)) return 0;
    uint32_t bands=((uint32_t)c->height+rows-1)/rows;
    if(bands>FLUX_REFRESH_MAX_BANDS) return 0;
    s->caps=*c; s->rows=rows; s->bands=bands; s->cursor=0; s->pending=0;
    for(unsigned i=0;i<sizeof(s->dirty);++i) s->dirty[i]=0;
    return 1;
}
static int dirty(const flux_refresh_t *s,unsigned i) {
    return (s->dirty[i/8]>>(i&7))&1;
}
static void mark(flux_refresh_t *s,unsigned i) {
    if(!dirty(s,i)) { s->dirty[i/8]|=(uint8_t)(1u<<(i&7)); ++s->pending; }
}
static void clear(flux_refresh_t *s,unsigned i) {
    s->dirty[i/8]&=(uint8_t)~(1u<<(i&7)); --s->pending;
}
int flux_refresh_dirty(flux_refresh_t *s,flux_rect_t r) {
    if(!s || !s->rows || !flux_display_clip(&s->caps,&r)) return 0;
    unsigned first=r.y/s->rows, last=((uint32_t)r.y+r.h-1)/s->rows;
    for(unsigned i=first;i<=last;++i) mark(s,i);
    return 1;
}
void flux_refresh_all(flux_refresh_t *s) {
    if(!s || !s->rows) return;
    for(unsigned i=0;i<s->bands;++i) mark(s,i);
}

flux_refresh_result_t flux_refresh_step(flux_refresh_t *s,uint32_t budget,
    uint32_t worst,uint16_t max_tiles,flux_refresh_clock_fn now,
    flux_refresh_tile_fn draw,void *ctx) {
    flux_refresh_result_t out={0};
    /* Limit elapsed arithmetic to an unambiguous half-counter interval. */
    if(!s || !s->rows || !now || !draw || !worst || worst>budget ||
       budget>INT32_MAX || !max_tiles || !s->pending) return out;
    uint32_t start=now(ctx);
    while(s->pending && out.tiles<max_tiles) {
        unsigned i=s->cursor;
        for(unsigned n=0;n<s->bands && !dirty(s,i);++n)
            if(++i==s->bands) i=0;
        uint32_t elapsed=now(ctx)-start;
        if(elapsed>budget || worst>budget-elapsed) break;
        uint16_t y=i*s->rows;
        uint16_t h=s->caps.height-y;
        if(h>s->rows) h=s->rows;
        /* Clear BEFORE callback: a new invalidation survives even if drawing succeeds. */
        clear(s,i);
        s->cursor=i+1==s->bands?0:i+1;
        int rc=draw(ctx,(flux_rect_t){0,y,s->caps.width,h});
        ++out.tiles;
        uint32_t after=now(ctx)-start;
        if(after-elapsed>worst || after>budget) out.overrun=1;
        if(rc<0) { mark(s,i); out.error=rc; }
        if(out.overrun || rc<0) break;
    }
    out.elapsed_us=now(ctx)-start;
    if(out.elapsed_us>budget) out.overrun=1;
    return out;
}
