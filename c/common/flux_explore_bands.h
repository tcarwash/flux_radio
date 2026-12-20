/* Existing K6 EXPLORE regional channel raster, shared with other
 * Flux receive backends. This is a discovery preset, not a universal
 * regulatory band plan. No hardware access. SPDX-License-Identifier: MIT */
#ifndef FLUX_EXPLORE_BANDS_H
#define FLUX_EXPLORE_BANDS_H
#include <stdint.h>
typedef struct {
  uint32_t lo, step, count;
  uint16_t snap;
} flux_ex_segment_t;

typedef struct {
  char name[6];
  uint8_t nseg;
  flux_ex_segment_t seg[3];
} flux_ex_band_t;

static const flux_ex_band_t flux_ex_bands[] = {
    {"ALL", 3, {{144000000u, 10000u, 400u, 5000u},
                 {223800000u, 20000u, 60u, 20000u},
                 {440000000u, 12500u, 400u, 12500u}}},
    {"2M", 1, {{144000000u, 10000u, 400u, 5000u}}},
    {"70CM", 2, {{440000000u, 12500u, 400u, 12500u},
                  {445000000u, 12500u, 400u, 12500u}}},
    {"1.25M", 1, {{222000000u, 20000u, 150u, 20000u}}},
};


#define FLUX_EX_BAND_COUNT (sizeof flux_ex_bands/sizeof *flux_ex_bands)
typedef struct { uint16_t offset; uint8_t part; } flux_ex_band_cursor_t;
/* Advance at most limit channels from one segment. Returns zero for
 * invalid arguments. Wraps without an extra empty block. */
static inline unsigned flux_ex_band_chunk(unsigned mode,flux_ex_band_cursor_t *c,
                                          unsigned limit,uint32_t *first,uint32_t *step){
    if(mode>=FLUX_EX_BAND_COUNT||!c||!limit||!first||!step)return 0;
    const flux_ex_band_t *b=&flux_ex_bands[mode];
    if(c->part>=b->nseg)return 0;
    const flux_ex_segment_t *g=&b->seg[c->part];
    if(c->offset>=g->count)return 0;
    unsigned n=g->count-c->offset;
    if(n>limit)n=limit;
    *first=g->lo+g->step*c->offset;*step=g->step;
    c->offset+=n;
    if(c->offset==g->count){c->offset=0;if(++c->part==b->nseg)c->part=0;}
    return n;
}
/* K6-inspired asymmetric floor tracking, one state per discovery block.
 * A sudden >=15 dB drop is held once; persistent drops are limited to
 * 3 dB per visit. Upward changes are accepted immediately. */
typedef struct {uint8_t level,held;} flux_ex_floor_t;
static inline unsigned flux_ex_floor_update(flux_ex_floor_t *f,unsigned measured){
    if(!measured||measured>255u)return f->level;
    unsigned prior=f->level;
    if(prior && measured+15u<=prior && !f->held){f->held=1;return prior;}
    f->held=0;
    if(prior && measured+3u<prior)measured=prior-3u;
    return f->level=(uint8_t)measured;
}
/* Accumulate 100 us ticks to a modulo-32-bit millisecond timebase,
 * retaining fractional ticks across the hardware counter wrap. */
typedef struct {uint32_t ticks,ms;uint8_t fraction;} flux_ex_clock_t;
static inline uint32_t flux_ex_clock_update(flux_ex_clock_t *c,uint32_t ticks){
    uint32_t delta=ticks-c->ticks;c->ticks=ticks;
    c->ms+=delta/10u;
    unsigned rem=delta%10u+c->fraction;
    c->ms+=rem/10u;c->fraction=(uint8_t)(rem%10u);
    return c->ms;
}
#endif
