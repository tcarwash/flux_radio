/* Flux receive services. Hardware-independent contract for module logic.
 *
 * Observations are approximate and receiver-dependent. "signal_dbm" is a
 * radio-reported RSSI estimate, not calibrated input power or a detector
 * of modulation. Diagnostic words have meaning ONLY when the backend
 * advertises those optional services; they are not generic PLL claims.
 *
 * No register addresses, GPIO, MCU/loader details, TX or allocation.
 * The backend owns all raw operations, including their safety policy.
 * This is a C source API, not a new K6M/U2M binary ABI.
 * SPDX-License-Identifier: MIT
 */
#ifndef FLUX_RX_HAL_H
#define FLUX_RX_HAL_H
#include <stdint.h>

/* All hooks use the same opaque receiver context. A backend may provide
 * only a subset; algorithms must require what they need before touching
 * hardware. Future radios may implement signal_dbm without an RF chip ID. */
typedef struct flux_rx_hal {
    const void *ctx;
    uint16_t (*device_id)(const void *);
    int (*signal_dbm)(const void *);
    uint16_t (*noise_diagnostic)(const void *);
    uint16_t (*status_diagnostic)(const void *);
    int (*wide_enabled)(const void *);
    void (*tune)(const void *, uint32_t hz, int wide);
    void (*delay_us)(const void *, uint32_t us);
    /* "Permitted to tune" is an RF safety/capability boundary, NOT a
     * guaranteed sensitivity or PLL-lock claim for that frequency. */
    int (*supports_hz)(const void *, uint32_t hz);
    /* A driver can still sample RSSI with an unreadable chip ID. Strict
     * raw status diagnostics are allowed only when this verifies their
     * interpretation on the observed hardware. */
    int (*diagnostics_valid)(const void *);
} flux_rx_hal_t;

enum flux_rx_require {
    FLUX_RX_ID           = 1u << 0,
    FLUX_RX_SIGNAL       = 1u << 1,
    FLUX_RX_NOISE_DIAG   = 1u << 2,
    FLUX_RX_STATUS_DIAG  = 1u << 3,
    FLUX_RX_WIDE_STATE   = 1u << 4,
    FLUX_RX_TUNE         = 1u << 5,
    FLUX_RX_DELAY        = 1u << 6,
    FLUX_RX_FREQUENCY    = 1u << 7,
    FLUX_RX_DIAG_CHECK   = 1u << 8
};
#define FLUX_RX_SCAN (FLUX_RX_SIGNAL | FLUX_RX_TUNE | FLUX_RX_DELAY | FLUX_RX_FREQUENCY)

static inline int flux_rx_has(const flux_rx_hal_t *rx, unsigned need) {
    if (!rx || !rx->ctx) return 0;
    if ((need & FLUX_RX_ID) && !rx->device_id) return 0;
    if ((need & FLUX_RX_SIGNAL) && !rx->signal_dbm) return 0;
    if ((need & FLUX_RX_NOISE_DIAG) && !rx->noise_diagnostic) return 0;
    if ((need & FLUX_RX_STATUS_DIAG) && !rx->status_diagnostic) return 0;
    if ((need & FLUX_RX_WIDE_STATE) && !rx->wide_enabled) return 0;
    if ((need & FLUX_RX_TUNE) && !rx->tune) return 0;
    if ((need & FLUX_RX_DELAY) && !rx->delay_us) return 0;
    if ((need & FLUX_RX_FREQUENCY) && !rx->supports_hz) return 0;
    if ((need & FLUX_RX_DIAG_CHECK) && !rx->diagnostics_valid) return 0;
    return 1;
}
#endif
