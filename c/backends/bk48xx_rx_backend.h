/* BK48xx / FD6818 receive-measurement backend for Flux RAM modules.
 *
 * ONLY this driver knows registers 0x00/0x0C/0x43/0x63/0x67, the RSSI
 * scaling, and the register-level diagnostic interpretation. This
 * adapter deliberately does NOT write raw registers or open a TX path.
 *
 * Both the K6 and UV-21 currently expose the same radio_api_t prefix,
 * but the loader ABIs remain different. Each radio binds this chipset
 * driver through its own target adapter, which checks its identity.
 * SPDX-License-Identifier: MIT
 */
#ifndef FLUX_BK48XX_RX_BACKEND_H
#define FLUX_BK48XX_RX_BACKEND_H
#include "../common/flux_rx_hal.h"
#include "../common/radio_api.h"

static inline uint16_t flux_bk_rx_device_id(const void *ctx) {
    return ((const radio_api_t *)ctx)->fd_read(0x00);
}
static inline int flux_bk_rx_diagnostics_valid(const void *ctx) {
    uint16_t chip=flux_bk_rx_device_id(ctx);
    return chip==0x4819u || chip==0x4829u;
}
static inline int flux_bk_rx_signal_dbm(const void *ctx) {
    uint16_t sample=((const radio_api_t *)ctx)->fd_read(0x67);
    return (int)((sample & 0x01ffu) >> 1) - 174;
}
static inline uint16_t flux_bk_rx_noise_diagnostic(const void *ctx) {
    return ((const radio_api_t *)ctx)->fd_read(0x63);
}
static inline uint16_t flux_bk_rx_status_diagnostic(const void *ctx) {
    return ((const radio_api_t *)ctx)->fd_read(0x0c);
}
static inline int flux_bk_rx_wide_enabled(const void *ctx) {
    return ((const radio_api_t *)ctx)->fd_read(0x43)==0x3028u;
}
static inline void flux_bk_rx_tune(const void *ctx, uint32_t hz, int wide) {
    ((const radio_api_t *)ctx)->tune(hz,wide);
}
static inline void flux_bk_rx_delay(const void *ctx, uint32_t us) {
    ((const radio_api_t *)ctx)->delay_us(us);
}

/* No RF read, tune, writing or PA operation during bind. Raw
 * status diagnostics require an explicit device-id verification;
 * ordinary RSSI surveys retain their historical measurement behavior
 * even when that chip ID is unavailable. Raw driver
 * access stays behind the adapter for the lifetime of a short module.
 * Validate pointers BEFORE any invocation of tune/clock/read. */
static inline int flux_bk_rx_bind(const radio_api_t *api,
                                  flux_rx_hal_t *out,unsigned need) {
    if(!api || !out || !api->fd_read) return 0;
    if ((need & FLUX_RX_TUNE) && !api->tune) return 0;
    if ((need & FLUX_RX_DELAY) && !api->delay_us) return 0;
    /* Independent field stores: copying a structure emits __aeabi_memcpy
     * at -Oz, unavailable to K6's freestanding ARMv6-M PIC loader. */
    out->ctx=api;
    out->device_id=flux_bk_rx_device_id;
    out->signal_dbm=flux_bk_rx_signal_dbm;
    out->noise_diagnostic=flux_bk_rx_noise_diagnostic;
    out->status_diagnostic=flux_bk_rx_status_diagnostic;
    out->wide_enabled=flux_bk_rx_wide_enabled;
    out->tune=api->tune ? flux_bk_rx_tune : 0;
    out->delay_us=api->delay_us ? flux_bk_rx_delay : 0;
    out->supports_hz=0; /* supplied by a target's RF safety policy */
    out->diagnostics_valid=flux_bk_rx_diagnostics_valid;
    return flux_rx_has(out,need & ~FLUX_RX_FREQUENCY);
}
#endif
