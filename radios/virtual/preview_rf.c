/* Host-only display lab adapter. SPDX-License-Identifier: MIT */
#include "rf_rx.h"
#include "../../c/common/flux_scan.h"

/* Output normalized intensity 0..255, one swept row in a synthetic scene.
 * Center is a demo-relative frequency, not an actual RF observation. */
int flux_virtual_preview_row(uint32_t frame, unsigned level, uint8_t *out, uint16_t count)
{
    if (!out || count != 96 || level > 255) return 0;
    flux_virtual_state_t state = {
        .now_us = (uint64_t)frame * 500000u, .narrow_half_hz = 2500,
        .wide_half_hz = 5000, .settle_us = 3000, .floor_dbm = -125
    };
    flux_virtual_signal_t signals[] = {
        {100000000u + 5000u * (44u + (frame/4u)%9u), (int16_t)(-125 + (int)(level*100u/255u)), 0, 0, 0},
        {100085000u, (int16_t)(-125 + (int)(level*50u/255u)), 0, 0, 0},
        {100360000u, (int16_t)(-125 + (int)(level*70u/255u)), 2000000u, 700000u, 0}
    };
    const flux_rf_t rf = {&state, signals, 3};
    flux_scan_t scan;
    if (!flux_scan_init(&scan, 100000000u, 5000u, count, 3000u, FLUX_RF_WIDE)) return 0;
    for (uint16_t i = 0; i < count; ++i) {
        int dbm;
        if (!flux_scan_step(&scan, &rf, &dbm)) return 0;
        out[i] = (uint8_t)((dbm+125)*255/100);
    }
    return 1;
}
