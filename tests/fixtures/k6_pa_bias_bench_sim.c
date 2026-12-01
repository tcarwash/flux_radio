/* EMULATOR ONLY — intentionally exercises the opt-in host guard.
 * NEVER install/flash on a physical radio. No safe operator RF procedure.
 */
#define K6_MODULE_LEVEL 3
#include "../../c/k6/k6_mod.h"
int k6_main(const k6_api_t *api) {
    if (api->fd_read(0x00) != 0x4829) return -1;
    /* REG19 must not be writable from a module while in RX. */
    if (api->fd_write(0x19, 0x1040) == 0) return -2;
    if (api->rx_hz() != 446000000u) return -3;
    if (api->tx_on(800u) != 0) return -4;
    if (api->tx_pa(0) != 0) { api->tx_off(); return -5; }
    if (api->fd_write(0x19, 0x104fu) == 0) { api->tx_off(); return -6; }
    if (api->fd_write(0x19, 0x1042u) == 0) { api->tx_off(); return -7; }
    if (api->fd_write(0x19, 0x1140u) == 0) { api->tx_off(); return -8; }
    if (api->fd_write(0x36, 0x00a2u) == 0) { api->tx_off(); return -9; }
    if (api->fd_write(0x19, 0x1040u) != 0) { api->tx_off(); return -10; }
    if (api->fd_read(0x19) != 0x1040u) { api->tx_off(); return -11; }
    /* Leave changed deliberately, host must turn PA off and restore REG19. */
    api->tx_off();
    if (api->fd_read(0x19) != 0x1041u) return -12;
    if (api->fd_write(0x19, 0x1040u) == 0) return -13;
    api->say("pa bias guarded: 1041->1040->restore");
    return 77;
}
