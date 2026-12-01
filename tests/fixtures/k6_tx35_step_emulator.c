/*
 * TX-35 fixture for a VIRTUAL K6 only.
 * This source must never be installed on a physical radio. The matching
 * physical experiment is blocked on a separate reviewed RF/dummy-load
 * manifest. This fixture verifies host register and watchdog sequencing.
 */
#ifndef TX35_VIRTUAL_BOARD_ONLY
#error "TX35 pilot is emulator-only; no physical RF module may be built"
#endif
#define K6_MODULE_LEVEL 3
#include "../../c/k6/k6_mod.h"

static int safe_wait(const k6_api_t *api, unsigned us) {
    while (us) {
        unsigned n = us>2000u ? 2000u : us;
        if (api->key_down() || km_power_switch_off()) return -3;
        api->delay_us(n);
        us -= n;
    }
    return 0;
}

int k6_main(const k6_api_t *api) {
    int stage=0,ret=0;
    if (api->level<3 || api->abi!=1u ||
        api->fd_read(0x00)!=0x4829u ||
        api->rx_hz()!=446000000u ||
        api->fd_read(0x19)!=0x1041u ||
        (api->fd_read(0x30)&2u) ||
        api->key_down() || km_power_switch_off())
        return -1;
    if (api->tx_on(650u)!=0) return -2;
    stage=1;
    if (api->tx_pa(0)!=0) { ret=-4; goto done; }
    if (api->fd_read(0x19)!=0x1041u) { ret=-5; goto done; }
    if (safe_wait(api,20000u)) { ret=-6; goto done; }
    if (api->tx_pa(1)!=0) { ret=-7; goto done; }
    if (safe_wait(api,75000u)) { ret=-8; goto done; }
    if (api->fd_write(0x19,0x1040u)!=0) { ret=-9; goto done; }
    if (api->fd_read(0x19)!=0x1040u) { ret=-10; goto done; }
    if (safe_wait(api,75000u)) { ret=-11; goto done; }
    if (api->fd_write(0x19,0x1041u)!=0) { ret=-12; goto done; }
    if (api->fd_read(0x19)!=0x1041u) { ret=-13; goto done; }
    if (safe_wait(api,75000u)) { ret=-14; goto done; }
    ret=63;
done:
    if (stage) {
        (void)api->tx_pa(0);
        api->tx_off();
    }
    return ret;
}
