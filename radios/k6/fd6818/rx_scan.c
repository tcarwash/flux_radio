/* Original FD6818 K6 adapter to portable Flux scan contract.
 * Rust retains ownership of the real RF driver and clock. Only RX callbacks
 * are exposed; there is no GPIO, TX, or storage operation in this bridge.
 * SPDX-License-Identifier: MIT */
#include <stdint.h>
#include <limits.h>
#include "../../../c/common/flux_rf.h"

typedef struct {
    void *ctx;
    void (*tune_rx)(void *, uint32_t, uint32_t);
    void (*wait_us)(void *, uint32_t);
    int32_t (*rssi_dbm)(void *);
} flux_rf_t;

#define FLUX_RF_RX_CAPS (FLUX_RF_CAP_TUNE | FLUX_RF_CAP_BANDWIDTH | FLUX_RF_CAP_RSSI | FLUX_RF_CAP_FM)

static inline void flux_rf_tune_rx(const flux_rf_t *r, uint32_t hz, flux_rf_bandwidth_t bw)
{ r->tune_rx(r->ctx, hz, (uint32_t)bw); }
static inline void flux_rf_wait_us(const flux_rf_t *r, uint32_t us)
{ r->wait_us(r->ctx, us); }
static inline int flux_rf_rssi_dbm(const flux_rf_t *r)
{ return r->rssi_dbm(r->ctx); }

#include "../../../c/common/flux_scan.h"

/* This first target is exclusively a 136-174 MHz receive experiment. */
int32_t flux_fd6818_measure(const flux_rf_t *r, uint32_t hz, uint32_t settle_us)
{
    if (!r || !r->ctx || !r->tune_rx || !r->wait_us || !r->rssi_dbm ||
        hz < 136000000u || hz > 174000000u || settle_us > 100000u)
        return INT32_MIN;
    flux_scan_t scan;
    if (!flux_scan_init(&scan, hz, 1000u, 1, settle_us, FLUX_RF_WIDE))
        return INT32_MIN;
    int result = 0;
    if (!flux_scan_step(&scan, r, &result))
        return INT32_MIN;
    return result;
}
