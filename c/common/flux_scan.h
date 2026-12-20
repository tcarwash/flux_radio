/* Small, bounded, receive-only sweep over a statically chosen RF adapter.
 * Include the target rf_rx.h first. SPDX-License-Identifier: MIT */
#ifndef FLUX_SCAN_H
#define FLUX_SCAN_H
#include "flux_rf.h"
#if !defined(FLUX_RF_RX_CAPS) || (FLUX_RF_RX_CAPS & (FLUX_RF_CAP_TUNE | FLUX_RF_CAP_BANDWIDTH | FLUX_RF_CAP_RSSI)) != (FLUX_RF_CAP_TUNE | FLUX_RF_CAP_BANDWIDTH | FLUX_RF_CAP_RSSI)
#error "Sweep requires tuning, bandwidth and RSSI"
#endif

typedef struct {
    uint32_t first_hz, step_hz, settle_us;
    uint16_t count, next;
    flux_rf_bandwidth_t bandwidth;
} flux_scan_t;

/* Caller validates the frequency range against the selected board. */
static inline int flux_scan_init(flux_scan_t *s, uint32_t first, uint32_t step,
                                 uint16_t count, uint32_t settle,
                                 flux_rf_bandwidth_t bandwidth)
{
    if (!s || !first || !step || !count ||
        (bandwidth != FLUX_RF_WIDE && bandwidth != FLUX_RF_NARROW) ||
        (uint32_t)(count - 1u) > (UINT32_MAX - first) / step)
        return 0;
    s->first_hz = first; s->step_hz = step; s->count = count;
    s->settle_us = settle; s->bandwidth = bandwidth; s->next = 0;
    return 1;
}

/* One bin per call. Caller can service UI and RF between bins. */
static inline int flux_scan_step(flux_scan_t *s, const flux_rf_t *rf, int *dbm)
{
    if (!s || !rf || !dbm || s->next >= s->count) return 0;
    flux_rf_tune_rx(rf, s->first_hz + s->step_hz * s->next, s->bandwidth);
    flux_rf_wait_us(rf, s->settle_us);
    *dbm = flux_rf_rssi_dbm(rf);
    ++s->next;
    return 1;
}
#endif
