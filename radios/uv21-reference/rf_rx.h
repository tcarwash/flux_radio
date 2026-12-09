/* UV-21 reference board receive services. SPDX-License-Identifier: MIT */
#ifndef FLUX_UV21_RF_RX_H
#define FLUX_UV21_RF_RX_H
#include "../../../c/common/flux_rf.h"
#include "base.h"
#define FLUX_RF_RX_CAPS (FLUX_RF_CAP_TUNE | FLUX_RF_CAP_BANDWIDTH | FLUX_RF_CAP_RSSI)
typedef struct { uint8_t unused; } flux_rf_t;
static inline void flux_rf_tune_rx(const flux_rf_t *rf,uint32_t hz,flux_rf_bandwidth_t bw) {
    (void)rf;bk_tune(hz,bw==FLUX_RF_WIDE);
}
static inline void flux_rf_wait_us(const flux_rf_t *rf,uint32_t us) {
    (void)rf;delay_us(us);
}
static inline int flux_rf_rssi_dbm(const flux_rf_t *rf) {
    (void)rf;return (int)((bk_read_reg(0x67)&0x1ffu)>>1)-174;
}
#endif
