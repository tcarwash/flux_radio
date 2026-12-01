/*
 * TX-35 B-chip read-only PA/PLL register census.
 * This is a non-transmitting API2 module. It must only execute while
 * receiving on 446 MHz. No fd_write(), tx_on(), tx_pa(), tune(), or flash
 * operations exist in this module.
 *
 * RX register readings do NOT establish under-TX PA settings.
 * SPDX-License-Identifier: MIT
 */
#define K6_MODULE_LEVEL 2
#include "../k6_mod.h"

static char *cat(char *p, const char *str) {
    while (*str) *p++ = *str++;
    return p;
}
static char *hex16(char *p, uint16_t n) {
    static const char h[] = "0123456789ABCDEF";
    unsigned shift;
    for (shift=0; shift<16; shift+=4)
        *p++ = h[(n >> (12u-shift)) & 15u];
    return p;
}
int k6_main(const k6_api_t *api) {
    char line[62], *p;
    uint16_t chip, state, bias, pa, power;
    if (!api || api->abi!=1u || api->level<2u) return -1;
    if (api->rx_hz()!=446000000u || api->key_down() ||
        km_power_switch_off()) return -2;
    state=api->fd_read(0x30);
    if (state & 2u) return -3; /* never inspect while TX keyed */
    chip=api->fd_read(0x00);
    bias=api->fd_read(0x19);
    pa=api->fd_read(0x36);
    power=api->fd_read(0x37);
    if (api->key_down() || km_power_switch_off() ||
        (api->fd_read(0x30) & 2u)) return -4;
    p=cat(line,"TX35 RX-only chip=");
    p=hex16(p,chip);
    p=cat(p," REG19=");p=hex16(p,bias);
    p=cat(p," REG30=");p=hex16(p,state);
    *p=0;api->say(line);
    p=cat(line,"TX35 RX-only REG36=");
    p=hex16(p,pa);
    p=cat(p," REG37=");p=hex16(p,power);
    *p=0;api->say(line);
    return chip==0x4829u ? 35 : -5;
}
