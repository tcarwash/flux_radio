/* Emulator-only KISS serial IRQ stress. Does not tune/key/transmit RF.
 * Runs through the real resident host module stack and USART1 ISR.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 14
#include "../k6_mod.h"
K6_MODULE_NAME("KISS IRQ");

#define N 64u
int k6_main(const k6_api_t *api) {
    unsigned i=0;
    uint32_t deadline;
    unsigned checksum=0;
    int status=64;
    uint8_t frame[6] = {0xc0, 0x00, 0x40, 0, 0, 0xc0};
    if (!api || api->level < 14u) return -1;
    if (api->kiss_mode(1) != 0) return -2;
    deadline = api->ms() + 2500u;
    while (i < N && api->ms() < deadline) {
        int byte = api->serial_read();
        if (byte < 0) {
            api->delay_us(250);
            continue;
        }
        if (byte != (int)i) {
            status = -3;
            goto exit_mode;
        }
        checksum = (checksum + (unsigned)byte) & 0xffffu;
        i++;
    }
    if (i != N) {
        status = -4;
        goto exit_mode;
    }
    frame[3] = (uint8_t)checksum;
    frame[4] = (uint8_t)(checksum >> 8);
    if (api->serial_write(frame, sizeof(frame)) != 0) {
        status = -5;
        goto exit_mode;
    }
exit_mode:
    api->kiss_mode(0);
    if (status == 64) api->say("KISS IRQ 64 bytes OK");
    return status;
}
