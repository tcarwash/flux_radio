/* Original K6 RF LIMITS receive-side measurement:
 * settle 40 ms on a narrow RX tune, inspect REG0C and average four
 * one-millisecond-spaced RSSI reads, as c/k6/mod/rflimits.c does.
 * Caller must enforce its board's receive frequency permissions BEFORE
 * calling. This header has no board registers, MMIO, TX or GPIO.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_RF_LIMITS_CORE_H
#define FLUX_RF_LIMITS_CORE_H
#include <stdint.h>
#include "flux_rx_hal.h"

static inline int flux_rf_limits_read_at(const flux_rx_hal_t *rx,uint32_t hz,
                                          uint16_t *status) {
    int s=0;
    rx->tune(rx->ctx,hz,0);
    rx->delay_us(rx->ctx,40000);
    *status=rx->status_diagnostic(rx->ctx);
    for(unsigned i=0;i<4;i++) {
        s+=rx->signal_dbm(rx->ctx);
        rx->delay_us(rx->ctx,1000);
    }
    return s/4;
}
#endif
