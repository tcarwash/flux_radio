/* SPDX-License-Identifier: MIT */
#include <assert.h>
#include "../../radios/k6/rf_rx.h"

static unsigned calls;
static uint32_t last_hz, last_us;
static int last_wide;
static uint16_t raw;

static void tune(uint32_t hz, int wide)
{
    ++calls;
    last_hz = hz;
    last_wide = wide;
}
static void delay(uint32_t us)
{
    ++calls;
    last_us = us;
}
static uint16_t read_reg(uint8_t reg)
{
    ++calls;
    assert(reg == 0x67);
    return raw;
}

int main(void)
{
    const flux_rf_t rx = {.tune = tune, .delay_us = delay, .fd_read = read_reg};
    flux_rf_tune_rx(&rx, 146520000u, FLUX_RF_WIDE);
    assert(calls == 1 && last_hz == 146520000u && last_wide == 1);
    flux_rf_wait_us(&rx, 3000);
    assert(calls == 2 && last_us == 3000);
    raw = 208;
    assert(flux_rf_rssi_dbm(&rx) == -70 && calls == 3);
    flux_rf_tune_rx(&rx, 443500000u, FLUX_RF_NARROW);
    assert(calls == 4 && last_hz == 443500000u && last_wide == 0);
    raw = 0xfe00;
    assert(flux_rf_rssi_dbm(&rx) == -174 && calls == 5);
    raw = 0xffff;
    assert(flux_rf_rssi_dbm(&rx) == 81 && calls == 6);
    return 0;
}
