/* Baofeng UV-21 receive backend; U2M ABI2 on ARMv7E-M.
 * Uses observed BK4829 receive register behavior behind shared services.
 * No K6 binaries, direct GPIO, TX or calibration writes cross this boundary.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_UV21_RX_BACKEND_H
#define FLUX_UV21_RX_BACKEND_H
#include "../../c/backends/bk48xx_rx_backend.h"
/* Narrow, observed-safe receiver windows. Out-of-range tune calls
 * must be denied by the source algorithm *before* touching hardware.
 * Safe tuning does not imply useful reception or a locked synthesizer. */
static inline int flux_uv21_rx_supports(const void *ctx,uint32_t hz) {
    (void)ctx;
    return (hz>=108000000u && hz<=173970000u) ||
           (hz>=220000000u && hz<=259970000u) ||
           (hz>=400000000u && hz<=519970000u);
}
static inline int flux_uv21_rx_bind(const radio_api_t *api,
                                    flux_rx_hal_t *rx,unsigned need) {
    if(!api || api->abi!=2u || api->level<1u)return 0;
    if(!flux_bk_rx_bind(api,rx,need & ~FLUX_RX_FREQUENCY))return 0;
    rx->supports_hz=flux_uv21_rx_supports;
    /* The chipset adapter already checked every requested service
     * except range; this target supplies range unconditionally. */
    return 1;
}
#endif
