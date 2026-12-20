/* Portable bounded transmission observation adapter. SPDX-License-Identifier: MIT */
#ifndef FLUX_EXPLORE_OBSERVE_H
#define FLUX_EXPLORE_OBSERVE_H
#include "flux_explore.h"

#define FLUX_EX_OBS_SLOTS 8u
#define FLUX_EX_OBS_MATCH_HZ 5000u
/* An interrupted acquisition must not join two unrelated bursts. */
#define FLUX_EX_OBS_MAX_GAP_MS 3000u
enum {FLUX_EX_UNKNOWN, FLUX_EX_ABSENT, FLUX_EX_PRESENT};
typedef struct {
    uint32_t hz, first_ms, last_ms, positive_ms;
    int16_t level;
    uint8_t positives, negatives;
} flux_ex_track_t;
typedef struct {
    flux_ex_track_t track[FLUX_EX_OBS_SLOTS];
} flux_ex_observer_t;

void flux_ex_observer_init(flux_ex_observer_t *o);
/* init also discards unclosed observations on range changes or app exit.
 * expire discards tracks with an excessive acquisition gap. Neither
 * fabricates a completed transmission. */
void flux_ex_observer_expire(flux_ex_observer_t *o,uint32_t now);
/* A fresh settled receiver observation at a channel, NOT a retained caret.
 * Call with monotonic modulo-32-bit milliseconds. A missing/unprobed
 * channel is UNKNOWN, not ABSENT. Return 1 only for a completed over.
 * One observation per channel per timestamp; absence/unknown must be
 * sampled at the track anchor (not an adjacent peak).
 * No RF, storage, or board-specific spur assumptions. */
int flux_ex_observe(flux_ex_observer_t *o,ex_t *e,uint32_t hz,uint32_t now,
                    unsigned state,int dbm);
#endif
