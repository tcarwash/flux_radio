/* Flux SURF's RF-independent wide-bin acquisition policy.
 * Reuses the original K6 20-kHz spaced sample centers. The caller owns
 * receiver leases, tuning, settling, key/power cancellation, and RSSI reads.
 * Half-open bin coverage permits an adjacent bin to own the boundary.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_SURF_SAMPLING_H
#define FLUX_SURF_SAMPLING_H
#include <stdint.h>
#include "flux_surf_lens.h"

#define FLUX_SURF_SUBSAMPLE_HZ 20000u

typedef struct {
    uint32_t next_hz;
    uint32_t end_hz;
    uint32_t step_hz; /* zero: exactly one read at center_hz */
} flux_surf_sample_plan_t;

static inline flux_surf_sample_plan_t flux_surf_sample_plan(
    uint32_t low_hz, uint32_t high_hz, uint32_t center_hz,
    uint32_t step_hz)
{
    flux_surf_sample_plan_t plan = {center_hz, 0, 0};
    if (!center_hz || !step_hz || high_hz <= low_hz ||
        high_hz - low_hz <= step_hz) return plan;
    /* Do not wrap near UINT32_MAX, and retain the original K6 half-step
     * starting point when the coverage is wider than one sample. */
    uint32_t half = step_hz / 2u;
    if (low_hz > UINT32_MAX - half) return plan;
    uint32_t first = low_hz + half;
    if (first >= high_hz) return plan;
    plan.next_hz = first;
    plan.end_hz = high_hz;
    plan.step_hz = step_hz;
    return plan;
}

/* Returns one requested frequency, or zero when the plan is exhausted.
 * Callers can stop after ANY read, so a held key or revoked RF lease
 * does not require the remaining samples to complete. No RF work here. */
static inline uint32_t flux_surf_sample_next(flux_surf_sample_plan_t *plan)
{
    if (!plan || !plan->next_hz) return 0;
    uint32_t hz = plan->next_hz;
    if (!plan->step_hz) plan->next_hz = 0;
    else if (hz >= plan->end_hz || hz > UINT32_MAX - plan->step_hz)
        plan->next_hz = 0;
    else {
        uint32_t next = hz + plan->step_hz;
        plan->next_hz = next < plan->end_hz ? next : 0;
    }
    return hz < plan->end_hz || !plan->step_hz ? hz : 0;
}

/* Same half-way-to-neighbors coverage as original K6 cov(). Computed
 * only when the lens bin falls inside a contiguous receiver range.
 * Caller may skip out-of-range sub-samples or fall back to its center. */
static inline int flux_surf_sample_coverage(
    uint32_t center_hz, const uint16_t *offsets, unsigned bin,
    uint32_t band_lo, uint32_t band_hi,
    uint32_t *low_hz, uint32_t *high_hz)
{
    if (!offsets || !low_hz || !high_hz ||
        bin >= FLUX_SURF_LENS_BINS) return 0;
    uint32_t hz = flux_surf_lens_frequency(
        center_hz, offsets, bin, band_lo, band_hi);
    if (!hz) return 0;
    unsigned d = bin < FLUX_SURF_LENS_HALF_BINS ?
        FLUX_SURF_LENS_HALF_BINS - bin : bin - FLUX_SURF_LENS_HALF_BINS;
    uint32_t outer = FLUX_SURF_LENS_UNIT_HZ *
        (d < FLUX_SURF_LENS_HALF_BINS ?
          offsets[d + 1u] - offsets[d] :
          offsets[d] - offsets[d - 1u]);
    uint32_t inner = d ? FLUX_SURF_LENS_UNIT_HZ *
        (offsets[d] - offsets[d - 1u]) : outer;
    uint32_t left = (bin < FLUX_SURF_LENS_HALF_BINS ? outer : inner) / 2u;
    uint32_t right = (bin < FLUX_SURF_LENS_HALF_BINS ? inner : outer) / 2u;
    if (hz < left || hz > UINT32_MAX - right) return 0;
    *low_hz = hz - left;
    *high_hz = hz + right;
    return 1;
}
#endif
