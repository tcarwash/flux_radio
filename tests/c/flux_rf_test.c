/* SPDX-License-Identifier: MIT */
#include <assert.h>
#include "../../radios/k6/rf_rx.h"
#include "../../c/common/flux_scan.h"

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

static uint16_t regs[256];
static unsigned writes;
static uint8_t wr_reg[16];
static uint16_t wr_value[16];

static uint16_t read_any(uint8_t reg)
{
    return regs[reg];
}

static int write_reg(uint8_t reg, uint16_t value)
{
    assert(writes < 16);
    wr_reg[writes] = reg;
    wr_value[writes++] = value;
    regs[reg] = value;
    return 0;
}

static void test_rx_controls(void)
{
    const flux_rf_t rx = {.fd_read = read_any, .fd_write = write_reg};
    flux_rf_saved_t saved = {.r47 = 0x6140, .r13 = 0x03be,
        .r73 = 0x1234, .r7e = 0x302e, .r3d = 0x123};
    flux_rf_audio_t af = 0;
    uint8_t zif = 0;
    flux_rf_demod(&rx, &saved, FLUX_RF_AM, &zif, &af, 0);
    assert(af == 0x6740 && zif == 0 && writes == 1 && wr_reg[0] == 0x73);
    writes = 0;
    flux_rf_demod(&rx, &saved, FLUX_RF_DSB, &zif, &af, 1);
    assert(af == 0x6540 && zif == 1 && writes == 3);
    assert(wr_reg[0] == 0x3d && wr_value[0] == 0);
    assert(wr_reg[2] == 0x47 && wr_value[2] == af);
    writes = 0;
    flux_rf_demod(&rx, &saved, FLUX_RF_FM, &zif, &af, 1);
    assert(wr_reg[0] == 0x3d && wr_value[0] == 0x123);
    assert(regs[0x73] == (0x1234 & ~0x10) && regs[0x47] == 0x6140);
    writes = 0;
    flux_rf_gain(&rx, &saved, 8);
    assert(writes == 2 && regs[0x13] == 0x031a && regs[0x7e] == 0xb02e);
    flux_rf_gain(&rx, &saved, 0);
    assert(regs[0x13] == 0x03be && regs[0x7e] == 0x302e);
    writes = 0;
    regs[0x4d] = 0x120a; regs[0x4e] = 0x340b;
    regs[0x4f] = 0x1223; regs[0x78] = 0x4567;
    flux_rf_monitor(&rx, &saved, 1);
    assert(writes == 4 && regs[0x4d] == 0x12ff && regs[0x4e] == 0x34ff);
    assert(regs[0x4f] == 0x7f7f && regs[0x78] == 0);
    flux_rf_monitor(&rx, &saved, 0);
    assert(writes == 8 && regs[0x4d] == 0x120a && regs[0x4e] == 0x340b);
    assert(regs[0x4f] == 0x1223 && regs[0x78] == 0x4567);
    writes = 0;
    flux_rf_restore(&rx, &saved, 1);
    assert(writes == 5 && wr_reg[0] == 0x47 && wr_reg[4] == 0x3d);
    assert(regs[0x73] == 0x1234 && regs[0x3d] == 0x123);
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
    test_rx_controls();
    flux_scan_t scan;
    int dbm;
    assert(flux_scan_init(&scan, 146520000, 5000, 2, 3000, FLUX_RF_WIDE));
    assert(flux_scan_step(&scan, &rx, &dbm) && dbm == 81);
    assert(calls == 9 && last_hz == 146520000 && last_us == 3000 && last_wide);
    assert(flux_scan_step(&scan, &rx, &dbm) && calls == 12 && last_hz == 146525000);
    assert(!flux_scan_step(&scan, &rx, &dbm) && calls == 12);
    return 0;
}
