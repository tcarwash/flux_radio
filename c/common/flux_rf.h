/* Portable receive service vocabulary. A target supplies flux_rf_t and inline
 * flux_rf_tune_rx(), flux_rf_wait_us(), flux_rf_rssi_dbm() in its adapter.
 * No vtable, allocation or target selection is required at runtime.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_RF_H
#define FLUX_RF_H
#include <stdint.h>

typedef enum {
    FLUX_RF_NARROW = 0,
    FLUX_RF_WIDE = 1
} flux_rf_bandwidth_t;

typedef enum {
    FLUX_RF_FM = 0,
    FLUX_RF_DSB = 1,
    FLUX_RF_AM = 2
} flux_rf_mode_t;

/* Compile-time adapter capability flags, not a runtime radio probe.
 * No TX or calibration claims are implied by these receive services. */
#define FLUX_RF_CAP_TUNE       (1u << 0)
#define FLUX_RF_CAP_BANDWIDTH  (1u << 1)
#define FLUX_RF_CAP_RSSI       (1u << 2)
#define FLUX_RF_CAP_FM         (1u << 3)
#define FLUX_RF_CAP_AM         (1u << 4)
#define FLUX_RF_CAP_DSB        (1u << 5)
#define FLUX_RF_CAP_GAIN       (1u << 6)
#define FLUX_RF_CAP_MONITOR    (1u << 7)
#define FLUX_RF_CAP_SPEAKER    (1u << 8)

/* RX tuning is restricted to the range validated by the caller and board.
 * Bandwidth is relative to the target's receive filters, not a fixed Hz value.
 * RSSI is a signed dBm estimate at the current tuning; it may be unsettled.
 * Wait is separate so applications can poll input before sampling.
 * This initial contract assumes a validated, synchronous RX service. It does
 * not promise calibration, successful tuning outside the board range, or TX. */
#endif
