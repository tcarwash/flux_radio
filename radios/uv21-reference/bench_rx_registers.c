/* Read-only UV-21 BK4829 safety/status snapshot through U2M RAM module.
 * Does not tune, transmit, open audio, write registers, or write NOR.
 * SPDX-License-Identifier: MIT */
#include "uv21_mod.h"

int um_main(const um_api_t *api, uint8_t *ram, uint32_t ram_len) {
    (void)ram; (void)ram_len;
    const uint16_t id=api->fd_read(0x00);
    const uint16_t pa=api->fd_read(0x36);
    const uint16_t af=api->fd_read(0x47);
    const uint16_t gain=api->fd_read(0x48);
    const uint16_t rx=api->fd_read(0x30);
    char line[60];
    char *p=um_put(line,"rx regs rf=");
    p=um_hex(p,id,4);
    p=um_put(p," pa=");
    p=um_hex(p,pa,4);
    p=um_put(p," af=");
    p=um_hex(p,af,4);
    p=um_put(p," gain=");
    um_hex(p,gain,4);
    api->say(line);
    p=um_put(line,"rx mode=");
    p=um_int(p,api->front_end(0));
    p=um_put(p," reg30=");
    p=um_hex(p,rx,4);
    p=um_put(p," homehz=");
    um_int(p,(int32_t)api->rx_hz());
    api->say(line);
    return (id==0x4829u && pa==0x0022u) ? 0 : -1;
}
