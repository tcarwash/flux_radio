/* SPDX-License-Identifier: MIT */
#include <assert.h>
#include <string.h>
#include "flux_refresh.h"
#include "flux_widgets.h"

typedef struct {
    flux_refresh_t *s;
    uint32_t now, cost;
    unsigned calls, ys[32];
    int fail, redirty;
} sim_t;
static uint32_t clock_us(void *ctx) { return ((sim_t*)ctx)->now; }
static int transfer(void *ctx, flux_rect_t r) {
    sim_t *m=ctx;
    assert(m->calls<32 && r.x==0 && r.w==m->s->caps.width);
    assert(r.y+r.h<=m->s->caps.height && r.h<=m->s->rows);
    m->ys[m->calls++]=r.y;
    m->now+=m->cost;
    if(m->redirty) flux_refresh_dirty(m->s,r);
    return m->fail;
}
static void schedule(void) {
    flux_display_caps_t c={128,65,FLUX_PIXEL_RGB565,6,10};
    flux_refresh_t s={0};
    assert(!flux_refresh_init(&s,&c,0));
    assert(flux_refresh_init(&s,&c,8) && s.bands==9 && !s.pending);
    assert(flux_refresh_dirty(&s,(flux_rect_t){0,7,1,2}));
    assert(s.pending==2);
    assert(flux_refresh_dirty(&s,(flux_rect_t){127,8,100,1}) && s.pending==2);
    assert(!flux_refresh_dirty(&s,(flux_rect_t){128,0,1,1}));
    sim_t m={.s=&s,.now=UINT32_MAX-50,.cost=100};
    flux_refresh_result_t r=flux_refresh_step(&s,99,100,4,clock_us,transfer,&m);
    assert(!r.tiles && s.pending==2);
    r=flux_refresh_step(&s,200,100,4,clock_us,transfer,&m);
    assert(r.tiles==2 && r.elapsed_us==200 && !r.overrun && !r.error && !s.pending);
    assert(m.ys[0]==0 && m.ys[1]==8);
    flux_refresh_all(&s); flux_refresh_all(&s);
    assert(s.pending==9);
    r=flux_refresh_step(&s,500,100,1,clock_us,transfer,&m);
    assert(r.tiles==1 && s.pending==8 && m.ys[2]==16);
    m.fail=-9;
    r=flux_refresh_step(&s,500,100,4,clock_us,transfer,&m);
    assert(r.tiles==1 && r.error==-9 && s.pending==8);
    m.fail=0; m.redirty=1;
    r=flux_refresh_step(&s,500,100,2,clock_us,transfer,&m);
    assert(r.tiles==2 && s.pending==8 && m.ys[4]==32 && m.ys[5]==40);
    m.redirty=0; m.cost=101;
    r=flux_refresh_step(&s,500,100,4,clock_us,transfer,&m);
    assert(r.tiles==1 && r.overrun && s.pending==7);
    m.cost=100;
    r=flux_refresh_step(&s,700,100,10,clock_us,transfer,&m);
    assert(r.tiles==7 && !r.overrun && !s.pending);
    c.height=257;
    assert(!flux_refresh_init(&s,&c,1));
}
static void raster(void) {
    flux_display_caps_t c={9,7,FLUX_PIXEL_MONO1,1,1};
    uint8_t buf[64]; memset(buf,0xa5,sizeof(buf));
    flux_tile_t t;
    flux_rect_t r={0,2,9,3};
    assert(flux_tile_stride(&c)==2 && flux_tile_bytes(&c,3)==6);
    assert(!flux_tile_init(&t,&c,r,buf,5));
    assert(flux_tile_init(&t,&c,r,buf,6));
    assert(buf[6]==0xa5);
    assert(flux_tile_fill(&t,(flux_rect_t){1,1,8,2},1));
    assert(buf[0]==0x7f && buf[1]==0x80 && buf[2]==0);
    assert(flux_tile_pixel(&t,1,2,0) && buf[0]==0x3f);
    assert(!flux_tile_pixel(&t,0,1,1) && !flux_tile_pixel(&t,9,2,1));
    assert(!flux_tile_fill(&t,r,2));
    c.format=FLUX_PIXEL_GRAY4;
    assert(flux_tile_stride(&c)==5 && flux_tile_init(&t,&c,r,buf,15));
    assert(flux_tile_fill(&t,r,10));
    assert(buf[0]==0xaa && buf[4]==0xa0);
    assert(flux_tile_pixel(&t,1,2,3) && buf[0]==0xa3);
    c.format=FLUX_PIXEL_RGB565;
    assert(flux_tile_stride(&c)==18 && flux_tile_init(&t,&c,r,buf,54));
    assert(flux_tile_fill(&t,(flux_rect_t){8,4,100,100},0xf81f));
    assert(buf[52]==0x1f && buf[53]==0xf8 && buf[51]==0 && buf[54]==0xa5);
}
/* Render the actual shared widgets through packed tiles. A tiled display
 * must produce exactly the same pixels as a whole-frame raster. */
typedef struct {
    flux_refresh_t refresh;
    flux_tile_t tile;
    uint8_t buffer[128], frame[512];
    uint32_t now;
    unsigned transferred;
} render_t;
static void widget_fill(void *ctx,flux_rect_t r,uint16_t color) {
    flux_tile_fill(ctx,r,color);
}
static void draw_signal(flux_tile_t *tile) {
    static const uint8_t bins[]={0,24,80,255,16,128,0,64,220};
    static const uint8_t history[]={0,64,128,255,16,32,48,64,80,96,112,128};
    const flux_spectrum_t spectrum={bins,sizeof(bins)};
    const flux_waterfall_t waterfall={history,4,3,4,2,sizeof(history)};
    const flux_display_ops_t ops={tile,widget_fill,0,0};
    assert(flux_widget_spectrum(&tile->caps,&ops,(flux_rect_t){0,0,17,6},&spectrum));
    assert(flux_widget_waterfall(&tile->caps,&ops,(flux_rect_t){0,6,17,3},&waterfall));
    assert(flux_widget_meter(&tile->caps,&ops,(flux_rect_t){0,9,17,4},150));
}
static uint32_t render_clock(void *ctx) { return ((render_t*)ctx)->now; }
static int render_transfer(void *ctx,flux_rect_t r) {
    render_t *m=ctx;
    assert(flux_tile_init(&m->tile,&m->refresh.caps,r,m->buffer,sizeof(m->buffer)));
    draw_signal(&m->tile);
    memcpy(m->frame+(uint32_t)r.y*m->tile.stride,m->buffer,r.h*m->tile.stride);
    m->now+=50; ++m->transferred;
    return 0;
}
static void parity(void) {
    for(unsigned f=FLUX_PIXEL_MONO1;f<=FLUX_PIXEL_RGB565;++f) {
        flux_display_caps_t c={17,13,f,1,1};
        render_t m={0};
        uint8_t reference[512];
        flux_tile_t full;
        assert(flux_tile_init(&full,&c,(flux_rect_t){0,0,c.width,c.height},reference,sizeof(reference)));
        draw_signal(&full);
        assert(flux_refresh_init(&m.refresh,&c,3));
        flux_refresh_all(&m.refresh);
        unsigned cycles=0;
        while(m.refresh.pending) {
            flux_refresh_result_t r=flux_refresh_step(&m.refresh,100,50,2,render_clock,render_transfer,&m);
            assert(r.tiles && !r.error && !r.overrun && r.elapsed_us<=100);
            ++cycles;
        }
        assert(cycles==3 && m.transferred==5);
        assert(!memcmp(reference,m.frame,flux_tile_bytes(&c,c.height)));
        /* Partial invalidation should touch only the one changed band. */
        assert(flux_refresh_dirty(&m.refresh,(flux_rect_t){4,8,2,1}));
        assert(m.refresh.pending==1);
        flux_refresh_result_t r=flux_refresh_step(&m.refresh,100,50,2,render_clock,render_transfer,&m);
        assert(r.tiles==1 && m.transferred==6);
        assert(!memcmp(reference,m.frame,flux_tile_bytes(&c,c.height)));
    }
}
int main(void) { schedule(); raster(); parity(); return 0; }
