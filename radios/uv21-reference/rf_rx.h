/* UV-21 reference board receive services. SPDX-License-Identifier: MIT */
#ifndef FLUX_UV21_RF_RX_H
#define FLUX_UV21_RF_RX_H
#include "../../../c/common/flux_rf.h"
#include "../../../c/common/flux_rx_health.h"
#include "base.h"
#define FLUX_RF_RX_CAPS (FLUX_RF_CAP_TUNE | FLUX_RF_CAP_BANDWIDTH | \
                         FLUX_RF_CAP_RSSI | FLUX_RF_CAP_SPEAKER | FLUX_RF_CAP_MONITOR)
/* Amp and BK monitor gates live in the original upstream BK receiver driver. */
void uv21_rx_monitor_set(int enabled);
int uv21_rx_monitor_enabled(void);
extern uint8_t surf_batt_t[6];
static inline flux_rx_health_t flux_uv21_health(void) {
    uint32_t raw=adc_read(BATT_ADC_CH);
    flux_rx_health_t state={
        (uint16_t)raw,
        flux_rx_battery_bars(raw,surf_batt_t,6),
        (uint8_t)flux_rx_battery_valid(raw,surf_batt_t,6),
        (uint8_t)uv21_rx_monitor_enabled()
    };
    return state;
}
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
