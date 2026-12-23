/*
 * Receive-only FD6818B register snapshot for GP0 microphone gain research.
 * API2 RAM module: NO transmitter, RFIC writes, GPIO/timers, SPI or flash.
 *
 * Values are observed in RX/standby, NOT during MICIN/GP0 TX ownership.
 * The historical REG_7D low five bits are not proof of analog GP0 PGA gain.
 * This module does not attempt paged/extended register reads.
 * SPDX-License-Identifier: MIT
 */
#define K6_MODULE_LEVEL 2
#include "../k6_mod.h"

static char *append(char *p, const char *s) {
    while (*s) *p++ = *s++;
    return p;
}

static char *hex16(char *p, unsigned v) {
    static const char HEX[] = "0123456789ABCDEF";
    for (unsigned k=0; k<4; k++) {
        *p++ = HEX[(v >> (12 - 4*k)) & 15u];
    }
    return p;
}

static void line(const k6_api_t *api, const char *tag1, unsigned value1,
                 const char *tag2, unsigned value2) {
    char out[56];
    char *p = append(out, "G0RX ");
    p=append(p, tag1);
    p=hex16(p, value1);
    p=append(p, " ");
    p=append(p, tag2);
    p=hex16(p, value2);
    *p=0;
    api->say(out);
}

int k6_main(const k6_api_t *api) {
    if (!api || api->abi != 1u || api->level < 2u) return -1;
    if (api->rx_hz() != 443500000u || api->key_down() || km_power_switch_off()) return -2;
    unsigned r30=api->fd_read(0x30);
    if (r30 & 2u) return -3;
    unsigned id=api->fd_read(0x00);
    if (id != 0x4829u) return -4;
    unsigned r18=api->fd_read(0x18);
    unsigned r19=api->fd_read(0x19);
    unsigned r7d=api->fd_read(0x7d);
    unsigned r47=api->fd_read(0x47);
    unsigned r48=api->fd_read(0x48);
    unsigned r64=api->fd_read(0x64);
    if (api->key_down() || km_power_switch_off() || (api->fd_read(0x30)&2u)) return -5;
    line(api,"CHIP=",id,"R30=",r30);
    line(api,"R18=",r18,"R19=",r19);
    line(api,"R7D=",r7d,"R47=",r47);
    line(api,"R48=",r48,"R64=",r64);
    return 18;
}
