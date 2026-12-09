/* Original Flux SURF peak qualification and confirmed-caret policy.
 * Receiver acquisition and rendering belong to target adapters. This is
 * shared userland logic, not a model of a particular RF chip.
 *
 * Levels use the original K6 encoding: dBm + 174, zero means unknown.
 * Record width is in 500-Hz units and records remain 8 bytes, preserving
 * the established K6 module ABI and memory arena. Caller owns all buffers.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_SURF_PEAKS_H
#define FLUX_SURF_PEAKS_H

#include <stdint.h>

#define FLUX_SURF_PEAK_MARGIN_DB 6u
#define FLUX_SURF_PEAK_SETTLED_DB 10u
#define FLUX_SURF_PEAK_CONFIRM_LIMIT 4u
#define FLUX_SURF_PEAK_PUSH 64u
#define FLUX_SURF_PEAK_MAX_HEIGHT 152u
#define FLUX_SURF_PEAK_UNIT_HZ 500u

typedef struct {
    uint32_t f;             /* strongest observed frequency */
    uint16_t w;             /* coverage/uncertainty in 500 Hz units */
    uint8_t h;              /* eight units per caret pixel; zero is free */
    uint8_t bad;            /* zero only after settled confirmation */
} flux_surf_peak_t;

/* The first of equal-strength adjacent bins is NOT a candidate: K6's
 * existing left-strict/right-nonstrict tie breaking is intentional.
 * Previous/incomplete bins (level 0) never produce positive peaks. */
static inline int flux_surf_is_peak(
    const uint8_t *level, unsigned count, unsigned i, unsigned floor)
{
    if (!level || i >= count || (unsigned)level[i] < floor + FLUX_SURF_PEAK_MARGIN_DB)
        return 0;
    unsigned v = level[i];
    if (i && level[i - 1] > v) return 0;
    if (i + 1 < count && level[i + 1] >= v) return 0;
    return 1;
}

/* Identical to K6's original floor_q(): take the lower quartile of known
 * bins; preserve the old floor if the window has no observations.
 * Scratch must hold at least 'count' bytes. */
static inline unsigned flux_surf_floor_quartile(
    const uint8_t *level, uint8_t *scratch, unsigned count, unsigned prior)
{
    if (!level || !scratch || !count) return prior;
    unsigned n = 0;
    for (unsigned i = 0; i < count; i++)
        if (level[i]) scratch[n++] = level[i];
    if (!n) return prior;
    unsigned q = n >> 2;
    for (unsigned i = 0; i <= q; i++)
        for (unsigned j = i + 1; j < n; j++)
            if (scratch[j] < scratch[i]) {
                uint8_t v = scratch[i];
                scratch[i] = scratch[j];
                scratch[j] = v;
            }
    return scratch[q];
}

/* The K6 FM-wide passband creates near-equal plateaus within the ±20-kHz
 * detail lens. The same passband-aware grouping applies on other backends.
 * It does not decide whether a signal is *confirmed*: that requires a
 * separate settled RF read. Input indices must be inside [0,count). */
static inline void flux_surf_peak_plateau(
    const uint8_t *level, unsigned count, unsigned i,
    unsigned center, unsigned inner_radius, unsigned *left, unsigned *right)
{
    unsigned a = i, z = i;
    unsigned v = level[i];
    unsigned low = center >= inner_radius ? center - inner_radius : 0u;
    unsigned high = center + inner_radius;
    if (high >= count) high = count - 1;
    while (a > low && z <= high && (unsigned)level[a-1] + 2u >= v) a--;
    while (z < high && a >= low && (unsigned)level[z+1] + 2u >= v) z++;
    *left = a;
    *right = z;
}

/* A record is confirmed only when 'bad' is zero and its caret is live.
 * The wider of the record's uncertainty or the channel spacing determines
 * the half-width that covers a neighboring received frequency. */
static inline int flux_surf_peak_good(
    const flux_surf_peak_t *pm, unsigned count, uint32_t hz,
    uint32_t channel_hz)
{
    if (!pm) return 0;
    for (unsigned k = 0; k < count; k++) {
        const flux_surf_peak_t *e = &pm[k];
        if (!e->h || e->bad) continue;
        uint32_t delta = e->f > hz ? e->f - hz : hz - e->f;
        uint32_t width = FLUX_SURF_PEAK_UNIT_HZ * e->w;
        if (width < channel_hz) width = channel_hz;
        if (delta <= width / 2u) return 1;
    }
    return 0;
}

/* A settled read confirms the selected listen frequency. Prefer matching
 * a live caret (nearest within half the larger width/channel); otherwise
 * reuse the lowest/first vacant record. This is K6 pm_heard(), factored
 * without RF or display dependencies. Width is supplied by the caller in
 * 500-Hz units to avoid a new division helper on constrained targets. */
static inline void flux_surf_peak_heard(
    flux_surf_peak_t *pm, unsigned count, uint32_t hz,
    uint32_t channel_hz, uint16_t channel_units)
{
    if (!pm || !count) return;
    flux_surf_peak_t *b = 0, *low = pm;
    uint32_t best = UINT32_MAX;
    for (unsigned k = 0; k < count; k++) {
        flux_surf_peak_t *e = &pm[k];
        if (e->h < low->h) low = e;
        if (!e->h) continue;
        uint32_t delta = e->f > hz ? e->f - hz : hz - e->f;
        uint32_t width = FLUX_SURF_PEAK_UNIT_HZ * e->w;
        if (width < channel_hz) width = channel_hz;
        if (delta <= width / 2u && delta < best) {
            best = delta;
            b = e;
        }
    }
    if (!b) {
        b = low;
        b->f = hz;
        b->w = channel_units;
        b->h = 0;
    }
    b->bad = 0;
    if (b->h < FLUX_SURF_PEAK_PUSH) b->h = FLUX_SURF_PEAK_PUSH;
}

/* Aging is separate from timing: the caller chooses the number of elapsed
 * fall units, and suppresses elapsed time when the radio is paused/parked. */
static inline void flux_surf_peak_decay(
    flux_surf_peak_t *pm, unsigned count, uint32_t elapsed_units)
{
    if (!pm || !elapsed_units) return;
    if (elapsed_units > 255u) elapsed_units = 255u;
    for (unsigned k = 0; k < count; k++)
        pm[k].h = (uint8_t)(pm[k].h > elapsed_units ? pm[k].h - elapsed_units : 0);
}

#endif
