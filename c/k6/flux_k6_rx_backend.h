/* K6 signed-module receive backend. K6M ABI1 remains unchanged.
 * The BK48xx register mapping lives in c/backends, not application code.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_K6_RX_BACKEND_H
#define FLUX_K6_RX_BACKEND_H
#include "../backends/bk48xx_rx_backend.h"
/* K6's historic laboratory modules scan down to 1 MHz and up to
 * 1298 MHz as exploratory measurements. This permits tuning, not
 * guaranteed RF coverage, calibration or front-end gain. */
static inline int flux_k6_rx_supports(const void *ctx,uint32_t hz) {
    (void)ctx;
    return hz>=1000000u && hz<=1298000000u;
}
static inline int flux_k6_rx_bind(const radio_api_t *api,
                                  flux_rx_hal_t *rx,unsigned need) {
    if(!api || api->abi!=1u || api->level<2u)return 0;
    if(!flux_bk_rx_bind(api,rx,need & ~FLUX_RX_FREQUENCY))return 0;
    rx->supports_hz=flux_k6_rx_supports;
    /* The chipset adapter already checked every requested service
     * except range; this target supplies range unconditionally. */
    return 1;
}
#endif
