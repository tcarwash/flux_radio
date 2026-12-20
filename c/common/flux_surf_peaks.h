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
#include "flux_surf_lens.h"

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


/* K6's original pm_push record machine.  This is a *split operation*:
 *   offer() changes the pure peak state and MAY request a settled read;
 *   finish() consumes that reading later. The receiver lease, tuning,
 *   settling and interruption policy belong to the board's caller.
 *
 * This preserves the exact 8-byte record layout, no extra module buffers,
 * matching ties, bad-record retry delay and the four-probe K6 budget.
 * An encoded settled value of zero means no reading was available, not 0dBm.
 * Width is in 500-Hz units, including the caller's cap for wide-bin
 * sub-sampling.  The candidate frequency is the strongest *actual read*,
 * not necessarily the channel raster frequency. */
typedef struct {
    uint16_t slot;
    uint8_t needs_read;     /* 1: schedule settled sample before finish() */
    uint8_t committed;      /* 1: record changed without another reading */
} flux_surf_offer_t;

static inline void flux_surf_peak_finish(
    flux_surf_peak_t *peaks, unsigned count, unsigned slot,
    uint32_t hz, uint16_t width_units, int settled_dbm,
    int floor_dbm, unsigned bad_retries)
{
    if (!peaks || slot >= count) return;
    flux_surf_peak_t *p = &peaks[slot];
    p->f = hz;
    p->w = width_units;
    p->bad = (uint8_t)(settled_dbm < floor_dbm +
                      (int)FLUX_SURF_PEAK_SETTLED_DB ? bad_retries : 0u);
    /* The first confirmed carrier has BOTH a quick spectral observation
     * and an independent settled RF read. Start it at 16 visual pixels,
     * so a short over seen in just one full sweep stays recognizable.
     * An unconfirmed noise bump still gets only the ordinary 8px
     * provisional height and remains invisible/unhoppable. Subsequent
     * confirmed sweeps push by 8px, as before. */
    p->h = (uint8_t)(p->bad ? FLUX_SURF_PEAK_PUSH :
                                 2u * FLUX_SURF_PEAK_PUSH);
}

static inline flux_surf_offer_t flux_surf_peak_offer(
    flux_surf_peak_t *peaks, unsigned count, uint32_t hz,
    uint16_t width_units, uint32_t channel_hz, uint8_t settled_encoded,
    int floor_dbm, unsigned bad_retries, int can_read)
{
    flux_surf_offer_t answer = {0, 0, 0};
    if (!peaks || !count || !hz || !width_units) return answer;
    unsigned low = 0, match = count;
    uint32_t best_delta = UINT32_MAX;
    for (unsigned k = 0; k < count; k++) {
        flux_surf_peak_t *p = &peaks[k];
        if (p->h < peaks[low].h) low = k;
        if (!p->h) continue;
        uint32_t delta = p->f > hz ? p->f - hz : hz - p->f;
        uint32_t span = FLUX_SURF_PEAK_UNIT_HZ *
            (p->w > width_units ? p->w : width_units);
        if (span < channel_hz) span = channel_hz;
        if (delta <= span / 2u && delta < best_delta) {
            best_delta = delta;
            match = k;
        }
    }
    int confirmed_now = settled_encoded &&
        ((int)settled_encoded - 174 >= floor_dbm +
            (int)FLUX_SURF_PEAK_SETTLED_DB);
    if (match < count) {
        flux_surf_peak_t *p = &peaks[match];
        if (!p->bad) {
            if (width_units <= p->w) p->f = hz, p->w = width_units;
            unsigned h = (unsigned)p->h + FLUX_SURF_PEAK_PUSH;
            p->h = (uint8_t)(h > FLUX_SURF_PEAK_MAX_HEIGHT ?
                             FLUX_SURF_PEAK_MAX_HEIGHT : h);
            answer.committed = 1;
            return answer;
        }
        if (confirmed_now) {
            p->bad = 0;
            if (width_units <= p->w) p->f = hz, p->w = width_units;
            answer.committed = 1;
            return answer;
        }
        /* K6 retries a previously bad signal after bad_retries sweeps.
         * A failed retry remains due when the RF read budget runs out. */
        if (--p->bad) return answer;
        p->bad = 1;
        low = match;
    }
    answer.slot = (uint16_t)low;
    if (settled_encoded) {
        flux_surf_peak_finish(peaks, count, low, hz, width_units,
                              (int)settled_encoded - 174,
                              floor_dbm, bad_retries);
        answer.committed = 1;
    } else if (can_read) {
        answer.needs_read = 1;
    }
    return answer;
}

/* Immediate confirmation while a sweep is still on the rising bin (not
 * a delayed after-sweep probe). Caller decrements its own bounded budget
 * and schedules the remainder of the hardware settle time. 'old_encoded'
 * is the bin's previous quick level; a moved lens may have borrowed it. */
static inline int flux_surf_peak_confirm_rise(
    int quick_dbm, int old_encoded, int floor_encoded, int full_sweep,
    int remaining_budget, int stale_lens, int already_confirmed)
{
    int quick = quick_dbm + 174;
    return full_sweep && remaining_budget &&
        quick >= floor_encoded + (int)FLUX_SURF_PEAK_MARGIN_DB &&
        (quick + 3 > old_encoded || stale_lens) && !already_confirmed;
}

/* The directional SIDE1/SIDE2 selection from K6's original SURF. The
 * caller supplies its existing raster policy; no RF tuning happens here.
 * Ties retain the first observed record, matching original K6 behavior. */
typedef uint32_t (*flux_surf_raster_fn)(void *ctx, uint32_t hz);

static inline int flux_surf_peak_select(
    const flux_surf_peak_t *peaks, unsigned count, uint32_t center_hz,
    uint32_t band_lo, uint32_t band_hi,
    flux_surf_raster_fn raster, void *raster_ctx,
    int direction, unsigned *slot, uint32_t *selected_hz)
{
    if (!peaks || !raster || !direction || !slot || !selected_hz)
        return 0;
    unsigned chosen = count;
    uint32_t best = 0;
    for (unsigned k = 0; k < count; k++) {
        const flux_surf_peak_t *p = &peaks[k];
        if (!p->h || p->bad || p->f < band_lo || p->f > band_hi) continue;
        /* The K6's custom udiv() must remain available without pulling
         * in __aeabi_uidivmod; different MCUs may supply native division. */
        uint32_t hz = raster(raster_ctx, p->f);
        if (direction > 0 ? (hz > center_hz &&
            (chosen == count || hz < best)) :
            (hz < center_hz && (chosen == count || hz > best))) {
            chosen = k;
            best = hz;
        }
    }
    if (chosen == count) return 0;
    *slot = chosen;
    *selected_hz = best;
    return 1;
}

/* An FM-wide 20-kHz response can produce TWO individually settled
 * local maxima on opposite sides of a single 25-kHz channel. The K6
 * scan's strongest observed tune positions can be 19 kHz apart even
 * though both imply the *same* channel-raster center. The existing
 * offer()/peak_good() matcher intentionally accepts only half-channel
 * separation; otherwise this one on-air signal becomes two remembered
 * carets and directional peak jumping misses the actual channel.
 *
 * Reconcile only when two *verified* observations map onto the same
 * channel raster, are farther apart than the ordinary half-channel
 * matcher, and no more than one channel apart. The caller applies this
 * only to well-resolved inner lens bins, not coarse wide bins. Keep the
 * existing uncertainty width; do not fabricate a calibrated carrier
 * frequency or a stronger reading. All RF reads stay outside common
 * userland. Future receivers can use the same operation with their own
 * raster, provided they have verified comparable passband behavior. */
static inline uint32_t flux_surf_peak_align_raster(
    flux_surf_peak_t *peaks, unsigned count, uint32_t observed_hz,
    uint32_t channel_hz, flux_surf_raster_fn raster, void *ctx)
{
    if (!peaks || !raster || !channel_hz) return observed_hz;
    const uint32_t channel = raster(ctx, observed_hz);
    for (unsigned k = 0; k < count; k++) {
        flux_surf_peak_t *p = &peaks[k];
        if (!p->h || p->bad) continue;
        uint32_t diff = p->f > observed_hz ?
            p->f - observed_hz : observed_hz - p->f;
        if (diff > channel_hz / 2u && diff <= channel_hz &&
            raster(ctx, p->f) == channel) {
            p->f = channel;
            return channel;
        }
    }
    return observed_hz;
}

/* The *selection* half of K6 refine_lens(): after jumping to a coarse
 * remembered peak, find the strongest bin within a bounded +/-20-kHz
 * detail lens, then choose the flat-top's outer sample positions.
 *
 * Returning two bin indices (rather than RF frequencies) lets targets use
 * their own compact strongest-read storage; K6 has uint32_t pk[], UV-21
 * has signed 250-Hz offsets. No RF read, tuning or timing occurs here.
 * An unchanged/insignificant center returns zero, as original K6 did. */
static inline int flux_surf_peak_refine_bins(
    const uint8_t *levels, const uint16_t *offsets,
    unsigned count, unsigned center_bin, unsigned radius,
    uint32_t center_hz, uint32_t band_lo, uint32_t band_hi,
    uint32_t max_offset_hz, unsigned *left, unsigned *right)
{
    if (!levels || !offsets || !left || !right ||
        count != FLUX_SURF_LENS_BINS ||
        center_bin != FLUX_SURF_LENS_HALF_BINS ||
        radius > FLUX_SURF_LENS_HALF_BINS || band_lo > band_hi)
        return 0;
    unsigned low = center_bin - radius, high = center_bin + radius;
    unsigned best = center_bin;
    for (unsigned i = low; i <= high; ++i) {
        unsigned distance = i < center_bin ? center_bin - i : i - center_bin;
        if (FLUX_SURF_LENS_UNIT_HZ * offsets[distance] > max_offset_hz)
            continue;
        if (flux_surf_lens_frequency_valid(center_hz, offsets, i,
                                            band_lo, band_hi) &&
            levels[i] > levels[best]) best = i;
    }
    if (best == center_bin || (unsigned)levels[best] <=
        (unsigned)levels[center_bin] + 1u) return 0;
    unsigned a = best, z = best;
    while (a > low && (unsigned)levels[a - 1u] + 2u >= levels[best]) --a;
    while (z < high && (unsigned)levels[z + 1u] + 2u >= levels[best]) ++z;
    *left = a;
    *right = z;
    return 1;
}

#endif
