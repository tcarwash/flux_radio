/* PA loop identification: pseudo-random APC target and driver code, between two marker bursts.
 * Bench only, dummy load: build with -DAPCS=<16 targets> (tools/ssb_bench/pa_fit.py). SPDX-License-Identifier: MIT */
#include "../k6_mod.h"
K6_MODULE_NAME("PA DYN");
#define N 8000u
static const uint8_t apc[] = {APCS};
#ifdef ONE
static const uint8_t drv[] = {ONE, ONE, ONE, ONE, ONE, ONE, ONE, ONE, ONE, ONE, ONE};
#else
static const uint8_t drv[] = {154, 152, 146, 145, 144, 138, 137, 136, 130, 129, 128};
#endif
static void mark(const k6_api_t *a) {
  unsigned i;
  a->fd_write(0x36, (uint16_t)(apc[15] << 8 | 154));
  for (i = 0; i < 20; i++) a->delay_us(1000);
  a->fd_write(0x36, 0x0002);
  for (i = 0; i < 30; i++) a->delay_us(1000);
}
int k6_main(const k6_api_t *a) {
  uint32_t x = 2463534242u, i, ha = 0, hc = 0, av = 0, c = 0;
  if (a->level < 7 || a->tx_on(0x80000000u | 25000u)) return -3;
  a->fd_write(0x36, 0x0002);
  for (i = 0; i < 300; i++) a->delay_us(1000);
  mark(a);
  for (i = 0; i < N; i++) {
    x ^= x << 13; x ^= x >> 17; x ^= x << 5;
    if (!ha) av = apc[x & 15u], ha = 8u + (x >> 4 & 31u);
    if (!hc) { c = x >> 12 & 15u; if (c > 10u) c -= 11u; hc = 1u + (x >> 16 & 7u); }
    ha--, hc--;
    a->fd_write(0x36, (uint16_t)(av << 8 | drv[c]));
    a->delay_us(500);
  }
  a->fd_write(0x36, 0x0002);
  for (i = 0; i < 30; i++) a->delay_us(1000);
  mark(a);
  i = a->fd_read(0x36);
  a->tx_off();
  return (int)i;
}
