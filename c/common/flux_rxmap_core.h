/* RX MAP's receive-only acquisition algorithm, extracted from the
 * established K6 c/k6/mod/rxmap.c for reuse by different Flux backends.
 * Sampling order, quick/settled timing and strongest/quietest selection
 * are identical. No UI, GPIO, chip writes, heap, TX or module lifecycle.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_RXMAP_CORE_H
#define FLUX_RXMAP_CORE_H
#include <stdint.h>
#include "flux_rx_hal.h"

typedef struct flux_rxmap_bin {
    int peak_dbm;
    int floor_dbm;
    uint16_t noise_reg;
    uint8_t strongest_step;
} flux_rxmap_bin_t;

static inline int flux_rxmap_dbm(const flux_rx_hal_t *rx) {
    return rx->signal_dbm(rx->ctx);
}

/* K6's RX MAP "full": settle then mean of four reads separated by 1 ms.
 * Keep casts/order exact to match existing signed right-shift semantics. */
static inline int flux_rxmap_full(const flux_rx_hal_t *rx, uint32_t hz,
                                  int wide, uint32_t settle_us) {
    rx->tune(rx->ctx,hz,wide);
    rx->delay_us(rx->ctx,settle_us);
    int sum=flux_rxmap_dbm(rx);
    for (unsigned i=1;i<4;i++) {
        rx->delay_us(rx->ctx,1000u);
        sum+=flux_rxmap_dbm(rx);
    }
    return sum >> 2;
}

/* A single RX MAP bin: rank at each quick sample, then settle at its
 * loudest and quietest positions. The caller supplies optional cancel
 * between reads. Return -2 for cancellation and -11 for an invalid plan.
 *
 * Validate bounds *before* a hardware tune; a malformed target manifest
 * must not wrap a frequency into an unrelated RF band.
 * nsteps <=127 because K6 RX MAP stores index/visited flag in one byte.
 */
static inline int flux_rxmap_measure_bin(
    const flux_rx_hal_t *rx, uint32_t start_hz, uint32_t step_hz,
    unsigned nsteps, int wide, uint32_t quick_us, uint32_t full_us,
    int (*cancel)(void *), void *cancel_ctx, flux_rxmap_bin_t *out)
{
    if (!flux_rx_has(rx,FLUX_RX_SCAN | FLUX_RX_NOISE_DIAG) || !out ||
        !start_hz || !step_hz || !nsteps || nsteps > 127 ||
        quick_us > 100000 || full_us < 1000 || full_us > 100000)
        return -11;
    /* ARMv6-M PIC modules do not link compiler 64-bit multiply or divide
     * helpers: validate using only bounded 32-bit additions. */
    volatile uint32_t last=start_hz; /* prohibit compiler turning this into uidiv */
    if(!rx->supports_hz(rx->ctx,last))return -11;
    for(unsigned i=1;i<nsteps;i++) {
        if(last>UINT32_MAX-step_hz)return -11;
        last+=step_hz;
        if(!rx->supports_hz(rx->ctx,last))return -11;
    }
    int hi=-999,lo=999;
    unsigned ihi=0,ilo=0;
    uint32_t f=start_hz;
    for (unsigned i=0;i<nsteps;i++,f+=step_hz) {
        if (cancel && cancel(cancel_ctx))return -2;
        rx->tune(rx->ctx,f,wide);
        rx->delay_us(rx->ctx,quick_us);
        int r=flux_rxmap_dbm(rx);
        if (r>hi)hi=r,ihi=i;
        if (r<lo)lo=r,ilo=i;
    }
    out->peak_dbm=flux_rxmap_full(rx,start_hz+ihi*step_hz,wide,full_us);
    out->noise_reg=rx->noise_diagnostic(rx->ctx);
    out->floor_dbm=flux_rxmap_full(rx,start_hz+ilo*step_hz,wide,full_us);
    out->strongest_step=(uint8_t)ihi;
    return 0;
}
#endif
