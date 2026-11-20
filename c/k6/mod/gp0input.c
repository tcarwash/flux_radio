/* gp0input: receive-only, read-only baseline for GP0 external-input research.
 * Does not change PB1 direction or RFIC GPIO routing. No TX.
 * A changing REG_0A alone is NOT proof of GP0 input routing on FD6818B.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#include "../k6_mod.h"

#define GPIOB_BASE 0x48000400u
#define GPIOB_MODER (*(volatile const uint32_t *)(uintptr_t)(GPIOB_BASE + 0x00u))
#define GPIOB_IDR (*(volatile const uint32_t *)(uintptr_t)(GPIOB_BASE + 0x10u))

static char *append(char *p, const char *s) { while (*s) *p++ = *s++; return p; }
static char *hex(char *p, unsigned v) {
  int i;
  for (i = 12; i >= 0; i -= 4) *p++ = "0123456789abcdef"[(v >> i) & 15];
  return p;
}
static void report(const k6_api_t *api, const char *tag, unsigned v) {
  char line[48], *p = append(line, tag);
  p = hex(p, v); *p = 0; api->say(line);
}
int k6_main(const k6_api_t *api) {
  unsigned i, ones = 0, transitions = 0, last, mode;
  if (api->level < 2) return -3;
  mode = (GPIOB_MODER >> 2) & 3u;
  if (mode != 0) { api->say("gp0input: PB1 not input; abort"); return -4; }
  report(api, "gp0input r33=", api->fd_read(0x33));
  report(api, "gp0input r34=", api->fd_read(0x34));
  report(api, "gp0input r51=", api->fd_read(0x51));
  report(api, "gp0input r0a=", api->fd_read(0x0a));
  last = (GPIOB_IDR >> 1) & 1u;
  for (i = 0; i < 256; ++i) {
    unsigned b;
    if (api->key_down()) { api->say("gp0input: key abort"); return -2; }
    b = (GPIOB_IDR >> 1) & 1u;
    ones += b; transitions += (b != last); last = b;
    api->delay_us(1000);
  }
  report(api, "gp0input ones=", ones);
  report(api, "gp0input edges=", transitions);
  report(api, "gp0input r0a_end=", api->fd_read(0x0a));
  return 0;
}
