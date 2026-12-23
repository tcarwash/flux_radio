/* Step the receiver through register settings while the PC records its audio (the AIOC's sound card).
 * RR_STEPS is a list of {ms, hz, n, reg, value, reg, value, ...}: before each step every register in
 * RR_REGS is put back, then the step's are written. n counts reg/value pairs, up to 7. hz 0 stays put.
 * Says "s <step> <rssi> <reg_65> <reg_6f>" at each step's middle. Receive only; restores everything.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#include "../k6_mod.h"
#define IO(x) (*(volatile uint32_t *)(uintptr_t)(x))
typedef struct { uint16_t ms; uint32_t hz; uint16_t n, rv[14]; } step_t;
static const step_t steps[] = {RR_STEPS};
static const uint8_t regs[] = {RR_REGS};
#define NR (sizeof regs)

static char *hex(char *p, uint32_t v, int n) {
  while (n--) *p++ = "0123456789abcdef"[v >> (4 * n) & 15];
  return p;
}
int k6_main(const k6_api_t *a) {
  uint16_t s[NR];
  uint32_t i, k, amp, home = a->rx_hz(), wide = a->fd_read(0x43) == 0x3028u;
  int r = 0;
  char line[61], *p;
  if (a->abi != 1 || a->fd_read(0x30) != 0xbff1u) return -4;
  for (i = 0; i < NR; i++) s[i] = a->fd_read(regs[i]);
  p = line, *p++ = 'b';
  for (i = 0; i < NR && p < line + 52; i++) *p++ = ' ', p = hex(p, s[i], 4);
  *p = 0, a->say(line);
  amp = IO(0x48000414u) & 4u;
  IO(0x48000418u) = 4u;                             /* the speaker amplifier, which also feeds the jack */
  for (k = 0; k < sizeof steps / sizeof steps[0] && !r; k++) {
    const step_t *t = &steps[k];
    uint32_t left;
    for (i = 0; i < NR; i++) a->fd_write(regs[i], s[i]);
    if (t->hz) a->tune(t->hz, 0);
    for (i = 0; i < t->n; i++)
      if (a->fd_write((uint8_t)t->rv[2 * i], t->rv[2 * i + 1])) r = -5;
    for (left = 0; left < t->ms && !r; left += 50) {
      a->delay_us(50000);
      if (a->key_down()) r = -3;
      if (left == (uint32_t)(t->ms / 100u) * 50u) {
        p = line, *p++ = 's', *p++ = ' ', p = hex(p, k, 2), *p++ = ' ';
        p = hex(p, a->fd_read(0x67), 4), *p++ = ' ', p = hex(p, a->fd_read(0x65), 4), *p++ = ' ', p = hex(p, a->fd_read(0x6f), 4);
        *p = 0, a->say(line);
      }
    }
  }
  for (i = NR; i--;) a->fd_write(regs[i], s[i]);
  if (!amp) IO(0x48000428u) = 4u;
  a->tune(home, wide);
  return r;
}
