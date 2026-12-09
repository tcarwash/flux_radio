/* Cooperative deadline-aware task dispatcher. SPDX-License-Identifier: MIT */
#ifndef FLUX_SCHEDULER_H
#define FLUX_SCHEDULER_H
#include <stdint.h>
#define FLUX_SCHED_MAX_TASKS 8u

/* Caller-owned task descriptors and counters. period_us=0 is best effort.
 * A periodic release has an implicit deadline at the next release.
 * The callback executes one bounded unit, never blocks on external events.
 * Return 0 for success, negative for fault. Ready may be NULL (always ready).
 * The dispatcher is serialized, not reentrant or ISR safe. */
typedef struct {
    void *ctx;
    int (*run)(void *);
    int (*ready)(void *);
    uint32_t period_us, worst_us, release;
    uint32_t runs, misses, overruns, max_response_us;
} flux_task_t;
typedef struct {
    flux_task_t *tasks;
    uint8_t count, cursor;
} flux_scheduler_t;
typedef struct {
    uint32_t idle_us; /* suggested wait if no unit ran, 0 if poll again */
    int error;
    uint8_t ran, task, overrun;
} flux_dispatch_t;

/* Time is wrapping uint32 microseconds. All periods and intervals between
 * observations must be less than half the counter range. No clock jumps.
 * Initialization releases periodic tasks at now; counters reset. */
int flux_scheduler_init(flux_scheduler_t *, flux_task_t *, uint8_t count, uint32_t now);
/* Execute at most one unit. Earliest-deadline released periodic task first;
 * best effort round robin only if its declared cost fits before every next
 * periodic release. No hard preemption; callback overruns are observed after
 * return. Missed old releases are discarded, never replayed in a burst. */
flux_dispatch_t flux_scheduler_step(flux_scheduler_t *, uint32_t (*clock)(void *), void *);
#endif
