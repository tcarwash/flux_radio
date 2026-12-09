/* Deterministic receiver model, never a physical-radio driver.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_VIRTUAL_RF_RX_H
#define FLUX_VIRTUAL_RF_RX_H
#include "../../c/common/flux_rf.h"
#define FLUX_RF_RX_CAPS (FLUX_RF_CAP_TUNE | FLUX_RF_CAP_BANDWIDTH | FLUX_RF_CAP_RSSI)

typedef struct {
    uint32_t hz;
    int16_t dbm;
    uint32_t period_us, on_us, phase_us; /* period 0 = continuous */
} flux_virtual_signal_t;

typedef struct {
    uint64_t now_us, tuned_us;
    uint32_t hz, narrow_half_hz, wide_half_hz, settle_us;
    int16_t floor_dbm;
    flux_rf_bandwidth_t bandwidth;
} flux_virtual_state_t;

typedef struct {
    flux_virtual_state_t *state;
    const flux_virtual_signal_t *signals;
    uint16_t count;
} flux_rf_t;

static inline void flux_rf_tune_rx(const flux_rf_t *rf, uint32_t hz,
                                   flux_rf_bandwidth_t bandwidth)
{
    rf->state->hz = hz;
    rf->state->bandwidth = bandwidth;
    rf->state->tuned_us = rf->state->now_us;
}
static inline void flux_rf_wait_us(const flux_rf_t *rf, uint32_t us)
{
    rf->state->now_us += us;
}

/* Ideal rectangular passband, strongest signal wins, linear settling in dB.
 * Not a calibrated power sum, IQ, noise distribution, or model of a specific chip. */
static inline int flux_rf_rssi_dbm(const flux_rf_t *rf)
{
    const flux_virtual_state_t *s = rf->state;
    uint32_t half = s->bandwidth == FLUX_RF_WIDE ? s->wide_half_hz : s->narrow_half_hz;
    int peak = s->floor_dbm;
    uint64_t age = s->now_us - s->tuned_us;
    for (uint16_t i = 0; i < rf->count; ++i) {
        const flux_virtual_signal_t *p = &rf->signals[i];
        uint32_t delta = p->hz > s->hz ? p->hz - s->hz : s->hz - p->hz;
        if (delta > half) continue;
        if (p->period_us &&
            ((s->now_us % p->period_us + p->phase_us % p->period_us) % p->period_us) >= p->on_us)
            continue;
        if (p->dbm > peak) peak = p->dbm;
    }
    if (s->settle_us && age < s->settle_us)
        peak = s->floor_dbm + (int)((uint64_t)(peak-s->floor_dbm)*age/s->settle_us);
    return peak;
}
#endif
