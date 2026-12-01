/* EMULATOR ONLY. Deliberately omit tx_off after one bounded down-step.
 * Host cleanup must drop PA, restore REG19 and enter RX on module return.
 * NEVER install this module on real hardware.
 */
#define K6_MODULE_LEVEL 3
#include "../../c/k6/k6_mod.h"
int k6_main(const k6_api_t *api) {
    if (api->fd_read(0x00) != 0x4829) return -1;
    if (api->rx_hz() != 446000000u) return -2;
    if (api->tx_on(800u) != 0) return -3;
    if (api->tx_pa(0) != 0) return -4;
    if (api->fd_write(0x19, 0x1040u) != 0) return -5;
    if (api->fd_read(0x19) != 0x1040u) return -6;
    return 91;  /* host must auto-dekey and restore */
}
