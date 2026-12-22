/* PA-on REG36 step list, 446 MHz dummy load, needs the K6_SSB_PAON_BENCH lab host.
 * Define LD_STEPS (list of {reg36, 100us ticks}), LD_LEASE and include this file.
 * The host refuses any code above the factory Low setting. SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
#ifndef LD_CHIP
#define LD_CHIP 0x4829u   /* bench K6; the Orange is 0x4819 with factory Low 0xaad7 */
#define LD_LOW 0xb4a2u
#endif
typedef struct { uint16_t code, ticks; } ld_step;
static const ld_step ld[] = { LD_STEPS };
int k6_main(const k6_api_t *a) {
  int r = -4;
  unsigned i;
  if (!a || a->abi != 1 || a->rx_hz() != 446000000u || a->fd_read(0) != LD_CHIP || a->key_down() ||
      km_power_switch_off() || (a->fd_read(0x30) & 2u) || KM_RSSI_DBM(a->fd_read(0x67)) >= -90)
    return -1;
  if (a->tx_on(LD_LEASE)) return -2;
  a->delay_us(60000);
  if (a->fd_read(0x36) != LD_LOW) { r = -3; goto done; }
  uint16_t due = (uint16_t)a->ticks();
  for (i = 0; i < sizeof ld / sizeof ld[0]; i++) {
    if (a->fd_write(0x36, ld[i].code)) { r = -(int)(100 + i); goto done; }
    due = (uint16_t)(due + ld[i].ticks);
    while ((int16_t)((uint16_t)a->ticks() - due) < 0) {
      if (a->key_down() || km_power_switch_off()) { r = -5; goto done; }
      a->delay_us(30);
    }
  }
  r = 95;
done:
  a->tx_pa(0);
  a->tx_off();
  a->say(r == 95 ? "ladder ok" : "ladder stopped");
  return r;
}
