/* Original K6 RF LIMITS receive-side measurement:
 * settle 40 ms on a narrow RX tune, inspect REG0C and average four
 * one-millisecond-spaced RSSI reads, as c/k6/mod/rflimits.c does.
 * Caller must enforce its board's receive frequency permissions BEFORE
 * calling. This header has no board registers, MMIO, TX or GPIO.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_RF_LIMITS_CORE_H
#define FLUX_RF_LIMITS_CORE_H
#include <stdint.h>
#include "radio_api.h"

static inline int flux_rf_limits_read_at(const radio_api_t *a,uint32_t hz,
                                          uint16_t *status) {
    int s=0;
    a->tune(hz,0);
    a->delay_us(40000);
    *status=a->fd_read(0x0c);
    for(unsigned i=0;i<4;i++) {
        s+=(int)((a->fd_read(0x67)&0x1ffu)>>1)-174;
        a->delay_us(1000);
    }
    return s/4;
}
#endif
