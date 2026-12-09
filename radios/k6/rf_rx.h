/* K6 receive adapter: preserve the existing module ABI and RF call sequence.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_K6_RF_RX_H
#define FLUX_K6_RF_RX_H
#include "../../c/common/flux_rf.h"
#include "../../c/k6/k6_mod.h"

typedef k6_api_t flux_rf_t;

static inline __attribute__((always_inline)) void flux_rf_tune_rx(
    const flux_rf_t *rf, uint32_t hz, flux_rf_bandwidth_t bandwidth)
{
    rf->tune(hz, bandwidth == FLUX_RF_WIDE);
}

static inline __attribute__((always_inline)) void flux_rf_wait_us(
    const flux_rf_t *rf, uint32_t us)
{
    rf->delay_us(us);
}

static inline __attribute__((always_inline)) int flux_rf_rssi_dbm(
    const flux_rf_t *rf)
{
    return KM_RSSI_DBM(rf->fd_read(0x67));
}
#endif
