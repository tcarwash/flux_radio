/* Portable RX health snapshot. Not a voltage or transmit-power estimate.
 * Radio-specific ADC calibration remains in the adapter. SPDX-License-Identifier: MIT */
#ifndef FLUX_RX_HEALTH_H
#define FLUX_RX_HEALTH_H
#include <stdint.h>
typedef struct {
    uint16_t battery_raw_adc;
    uint8_t battery_bars;     /* 0..4 using target's factory/fallback thresholds */
    uint8_t battery_valid;
    uint8_t monitor_active;   /* explicit RX-only audio monitor, no TX */
} flux_rx_health_t;
/* Factory voltage thresholds are ascending, with t0/t1 reserved for low
 * battery and four bars at t2/t3/t4/t5. The upstream UV-21 SURF port checked
 * them in reverse, displaying four bars for almost any ADC reading.
 * If thresholds are blank or not increasing, report invalid, not fake volts.
 * Factory ADC divider is unmeasured; no mV conversion is supplied. */
static inline int flux_rx_battery_valid(uint32_t adc,
                                       const uint8_t *thresholds,
                                       unsigned count) {
    if (adc>4095u || !thresholds || count!=6u) return 0;
    for (unsigned i=1;i<6u;i++)
        if (thresholds[i] <= thresholds[i-1]) return 0;
    return 1;
}
static inline uint8_t flux_rx_battery_bars(uint32_t raw_adc,
                                           const uint8_t *thresholds,
                                           unsigned count) {
    if(!flux_rx_battery_valid(raw_adc,thresholds,count)) return 0;
    const uint32_t level=(raw_adc>>4)&0xffu;
    return (uint8_t)(level>thresholds[5]?4:
                     level>thresholds[4]?3:
                     level>thresholds[3]?2:
                     level>thresholds[2]?1:0);
}
#endif
