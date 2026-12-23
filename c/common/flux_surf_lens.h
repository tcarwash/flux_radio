/* The original Flux/K6 SURF logarithmic tuning lens, portable across RF backends.
 * Only computes bin frequencies: no GPIO, tuning, scan policy or renderer.
 * 63 symmetric bins, 500-Hz fixed-point unit; index 31 is the center.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_SURF_LENS_H
#define FLUX_SURF_LENS_H
#include <stdint.h>
#define FLUX_SURF_LENS_HALF_BINS 31u
#define FLUX_SURF_LENS_BINS 63u
#define FLUX_SURF_LENS_SPAN_COUNT 6u
#define FLUX_SURF_LENS_UNIT_HZ 500u

/* Original K6 spans: +-100k, 250k, 500k, 1M, 2.5M, 5M.
 * These Q12 growth parameters retain the exact K6 SURF bin geometry. */
static const uint16_t flux_surf_lens_k[FLUX_SURF_LENS_SPAN_COUNT] =
    {82, 344, 520, 688, 906, 1070};
static const uint16_t flux_surf_lens_g[FLUX_SURF_LENS_SPAN_COUNT] =
    {60201, 11442, 6458, 4196, 2620, 1925};

/* Fast path for validated compile-time/runtime span indices, as in K6 SURF.
 * All 32 output cells and a span index in [0,5] are required. This macro
 * is deliberately expanded at its call site to avoid a K6 module-size cost. */
#define FLUX_SURF_LENS_OFFSETS_VALID(off, span_index) do { \
    uint32_t g0 = flux_surf_lens_g[(span_index)], g = g0, \
             k = flux_surf_lens_k[(span_index)], j, v; \
    (off)[0] = 0; \
    for (j = 1; j <= FLUX_SURF_LENS_HALF_BINS; j++) { \
        g += (g * k) >> 12; \
        v = (g - g0 + 128) >> 8; \
        (off)[j] = (uint16_t)(v > (off)[j - 1] ? v : (off)[j - 1] + 1u); \
    } \
} while (0)

static inline void flux_surf_lens_offsets_valid(uint16_t *off, unsigned span_index) {
    FLUX_SURF_LENS_OFFSETS_VALID(off,span_index);
}

/* Checked API for callers receiving an untrusted span or pointer. */
static inline int flux_surf_lens_offsets(uint16_t *off, unsigned span_index) {
    if(!off || span_index>=FLUX_SURF_LENS_SPAN_COUNT)return 0;
    flux_surf_lens_offsets_valid(off,span_index);
    return 1;
}

/* Fast path for a known-valid bin 0..62 and bounded contiguous band.
 * Exactly follows K6 SURF's original overflow and band-edge decisions. */
static inline uint32_t flux_surf_lens_frequency_valid(
    uint32_t center, const uint16_t *off, unsigned bin,
    uint32_t band_lo, uint32_t band_hi)
{
    unsigned dist = bin < FLUX_SURF_LENS_HALF_BINS ?
        FLUX_SURF_LENS_HALF_BINS-bin : bin-FLUX_SURF_LENS_HALF_BINS;
    uint32_t o=FLUX_SURF_LENS_UNIT_HZ*off[dist],f;
    if(bin<FLUX_SURF_LENS_HALF_BINS) {
        if(center<o)return 0;
        f=center-o;
    } else {
        f=center+o;
        if(f<center)return 0;
    }
    return f>=band_lo && f<=band_hi?f:0;
}

/* Checked API for an untrusted bin index/center/receive range. */
static inline uint32_t flux_surf_lens_frequency(
    uint32_t center, const uint16_t *off, unsigned bin,
    uint32_t band_lo, uint32_t band_hi)
{
    if(!off || bin>=FLUX_SURF_LENS_BINS || band_lo>band_hi)return 0;
    return flux_surf_lens_frequency_valid(center,off,bin,band_lo,band_hi);
}
#endif
