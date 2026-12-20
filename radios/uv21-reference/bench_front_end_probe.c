/* RX-only front-end path diagnostic for UV-21 Pro V4 hardware validation.
 * Run as a signed RAM U2M module; no Flash/NOR writes or PA activation.
 * Uses the existing upstream front_end() mode selector, not raw GPIO writes.
 * SPDX-License-Identifier: MIT */
#include "uv21_mod.h"

static const uint32_t frequencies[] = {
    146520000u, 162550000u, 163550000u, 439500000u
};

/* Average six RSSI readings after a modest RF settle. Units 0.5 dBm. */
static int level2(const um_api_t *api, uint32_t hz) {
    api->tune(hz, 1);
    um_wait_us(api, 50000u);
    int total=0;
    for(unsigned i=0;i<6u;i++) {
        total+=um_rssi2(api);
        api->delay_us(4000u);
    }
    return (total>=0 ? total+3 : total-3)/6;
}
static void emit(const um_api_t *api, int mode, uint32_t hz, int level) {
    char line[54];
    char *p=um_put(line,"fe mode=");
    p=um_int(p,mode);
    p=um_put(p," hz=");
    p=um_int(p,(int32_t)hz);
    p=um_put(p," rssi=");
    um_half_db(p,level);
    api->say(line);
}
int um_main(const um_api_t *api, uint8_t *ram, uint32_t ram_len) {
    (void)ram;(void)ram_len;
    const int saved=api->front_end(0)&3;
    char line[44];
    char *p=um_put(line,"fe start saved=");
    um_int(p,saved);
    api->say(line);
    unsigned n=0;
    for(int mode=0;mode<4;mode++) {
        int current=api->front_end(0)&3;
        int actual=api->front_end((mode-current)&3);
        if(actual!=mode) {
            api->say("fe error mode");
            break;
        }
        for(unsigned i=0;i<sizeof frequencies/sizeof frequencies[0];i++) {
            emit(api,mode,frequencies[i],level2(api,frequencies[i]));
            n++;
        }
    }
    int current=api->front_end(0)&3;
    int restored=api->front_end((saved-current)&3);
    api->tune(api->rx_hz(),1);
    p=um_put(line,"fe done restored=");
    p=um_int(p,restored);
    p=um_put(p," rows=");
    um_int(p,(int32_t)n);
    api->say(line);
    return restored==saved ? (int)n : -1;
}
