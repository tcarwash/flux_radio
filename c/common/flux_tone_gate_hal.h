/* Timed CW-style tone presence: semantic RX input, not PCM or IQ.
 * K6 uses the FD6818 detector; future backends may supply equivalent
 * events with a different RF chipset or from decoded PCM.
 * The caller supplies the monotonic host-clock value at the START of
 * the poll; the backend tags the observation, not a disciplined ADC
 * sample timestamp. Dropouts are NOT valid mark/space transitions.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_TONE_GATE_HAL_H
#define FLUX_TONE_GATE_HAL_H
#include <stdint.h>
#include "flux_timed_rx_hal.h"

typedef struct flux_tone_gate_event {
    uint32_t monotonic_ms;
    uint8_t keyed;
    uint8_t tone_bin;
    uint8_t quality_flags;   /* FLUX_TIMED_* */
    uint8_t reserved;
} flux_tone_gate_event_t;

typedef struct flux_tone_gate_hal {
    const void *ctx;
    uint8_t clock;           /* must be HOST_POLL_MS for K6 */
    int (*start)(const void *ctx, const uint8_t *tone_coefficients,
                 uint8_t count, unsigned threshold, unsigned idle,
                 int speaker_monitor);
    int (*poll)(const void *ctx,uint32_t observation_ms,
                flux_tone_gate_event_t *event);
    void (*stop)(const void *ctx);
} flux_tone_gate_hal_t;

static inline int flux_tone_gate_ready(const flux_tone_gate_hal_t *h) {
    return h && h->ctx && h->clock==FLUX_CLOCK_HOST_POLL_MS &&
           h->start && h->poll && h->stop;
}
static inline int flux_tone_gate_event_valid(const flux_tone_gate_event_t *e) {
    return e && e->keyed<=1 && e->tone_bin<16 && !e->reserved &&
           !(e->quality_flags & ~(FLUX_TIMED_DISCONTINUITY|
                                  FLUX_TIMED_OVERRUN|
                                  FLUX_TIMED_SYNTHETIC|
                                  FLUX_TIMED_TIME_UNCERTAIN));
}
#endif
