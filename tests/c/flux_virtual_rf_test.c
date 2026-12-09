/* SPDX-License-Identifier: MIT */
#include <assert.h>
#include "../../radios/virtual/rf_rx.h"
#include "../../c/common/flux_scan.h"

int main(void)
{
    flux_virtual_state_t state = {
        .narrow_half_hz = 1000, .wide_half_hz = 5000,
        .settle_us = 3000, .floor_dbm = -120
    };
    const flux_virtual_signal_t signals[] = {
        {146520000, -60, 0, 0, 0},
        {146550000, -80, 100000, 10000, 0}
    };
    const flux_rf_t rf = {&state, signals, 2};
    flux_rf_tune_rx(&rf, 146520000, FLUX_RF_NARROW);
    assert(flux_rf_rssi_dbm(&rf) == -120);
    flux_rf_wait_us(&rf, 1500);
    assert(flux_rf_rssi_dbm(&rf) == -90);
    flux_rf_wait_us(&rf, 1500);
    assert(flux_rf_rssi_dbm(&rf) == -60);
    flux_rf_tune_rx(&rf, 146524000, FLUX_RF_NARROW);
    flux_rf_wait_us(&rf, 3000);
    assert(flux_rf_rssi_dbm(&rf) == -120);
    flux_rf_tune_rx(&rf, 146524000, FLUX_RF_WIDE);
    flux_rf_wait_us(&rf, 3000);
    assert(flux_rf_rssi_dbm(&rf) == -60);
    state.now_us = 100000;
    flux_rf_tune_rx(&rf, 146550000, FLUX_RF_NARROW);
    flux_rf_wait_us(&rf, 3000);
    assert(flux_rf_rssi_dbm(&rf) == -80);
    flux_rf_wait_us(&rf, 7000);
    assert(flux_rf_rssi_dbm(&rf) == -120);
    flux_scan_t scan;
    int dbm;
    assert(!flux_scan_init(&scan, UINT32_MAX-1, 2, 2, 3000, FLUX_RF_WIDE));
    assert(!flux_scan_init(&scan, 146510000, 0, 3, 3000, FLUX_RF_WIDE));
    assert(!flux_scan_init(&scan, 146510000, 10000, 0, 3000, FLUX_RF_WIDE));
    assert(flux_scan_init(&scan, 146510000, 10000, 3, 3000, FLUX_RF_NARROW));
    const uint64_t start = state.now_us;
    assert(flux_scan_step(&scan, &rf, &dbm) && dbm == -120);
    assert(flux_scan_step(&scan, &rf, &dbm) && dbm == -60);
    assert(flux_scan_step(&scan, &rf, &dbm) && dbm == -120);
    assert(!flux_scan_step(&scan, &rf, &dbm));
    assert(state.now_us == start + 9000 && state.hz == 146530000);
    return 0;
}
