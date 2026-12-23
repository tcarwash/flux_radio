/*
 * TX-35 qualitative AM/PM PA-step proof, one-shot bench ONLY.
 * Compilation requires deliberate TX35_ONE_SHOT_DUMMY_LOAD build gate.
 *
 * This module is deliberately more constrained than the legacy TX29:
 * source-fixed 446.000 MHz, source-fixed literal REG19 values, chip ID,
 * RX and keyed registers and PA gate must match. Exactly one downward
 * 0x1041 -> 0x1040 -> 0x1041 step, no REG36 write or upward excursion.
 * Host independently enforces tx_on() watchdog of 650 ms. Physical
 * installation requires approved one-shot operator dummy-load procedure,
 * not just a successful compile or emulator run.
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef TX35_ONE_SHOT_DUMMY_LOAD
#error "TX35 pilot is NOT a general radio module"
#endif
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"

static int safe_delay(const k6_api_t *api,unsigned usec) {
    while (usec) {
        unsigned span=usec>2000u ? 2000u:usec;
        if (api->key_down() || km_power_switch_off()) return -1;
        api->delay_us(span);
        usec-=span;
    }
    return api->key_down() || km_power_switch_off() ? -1:0;
}

int k6_main(const k6_api_t *api) {
    uint16_t initial=0;
    int started=0,changed=0,rc=-1;
    if (!api || api->abi!=1 || api->level<3 ||
        api->rx_hz()!=446000000u ||
        api->fd_read(0x00)!=0x4829 ||
        (api->fd_read(0x30)&2) ||
        api->fd_read(0x19)!=0x1041 ||
        api->key_down() || km_power_switch_off()) return -1;
    /* The host watchdog is independent from this module's progress. */
    if (api->tx_on(650u)!=0) return -2;
    started=1;
    if (api->tx_pa(0)!=0) {rc=-3;goto stop;}
    /* Requires low-power UHF driver's *whole word*, not only low bits. */
    if (api->fd_read(0x30)!=0xC1FA ||
        api->fd_read(0x36)!=0x0022) {rc=-4;goto stop;}
    initial=api->fd_read(0x19);
    if (initial!=0x1041) {rc=-5;goto stop;}
    if (safe_delay(api,20000u)) {rc=-6;goto stop;}
    if (api->tx_pa(1)!=0) {rc=-7;goto stop;}
    if (api->fd_read(0x36)!=0xFFA2) {rc=-8;goto stop;}
    if (safe_delay(api,75000u)) {rc=-9;goto stop;}
    /* Only bounded DOWNWARD step, never any increase above source bias. */
    if (api->fd_read(0x19)!=initial ||
        api->fd_read(0x36)!=0xFFA2) {rc=-10;goto stop;}
    changed=1;  /* Set BEFORE write so any bad readback restores. */
    if (api->fd_write(0x19,0x1040)!=0 ||
        api->fd_read(0x19)!=0x1040) {rc=-11;goto stop;}
    if (safe_delay(api,75000u)) {rc=-12;goto stop;}
    if (api->fd_write(0x19,0x1041)!=0 ||
        api->fd_read(0x19)!=0x1041) {rc=-13;goto stop;}
    if (safe_delay(api,75000u)) {rc=-14;goto stop;}
    rc=63;
stop:
    /* RF OFF before cleanup writes. Always attempt host TX-off. */
    (void)api->tx_pa(0);
    if (changed) {
        (void)api->fd_write(0x19,0x1041);
        if (api->fd_read(0x19)!=0x1041) rc=-15;
    }
    if (started) api->tx_off();
    return rc;
}
