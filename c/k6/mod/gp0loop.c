/* Receive-only GP0 loopback: weak MCU pull resistors, never output mode.
 * A successful result proves correlation only, not CDCSS input routing.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#include "../k6_mod.h"
K6_MODULE_NAME("GP0 LOOP");

#define GPIOB 0x48000400u
#define PUPDR (GPIOB + 0x0cu)
#define IDR (GPIOB + 0x10u)
#define PULL_MASK (3u << 2)
#define GP0_OEB 0x0100u
#define RCC_AHBENR 0x40021014u
#define RCC_APB2ENR 0x40021018u
#define DMA_CCR1 0x40020008u
#define TIM17EN (1u << 18)
#ifndef GP0_TEST
static uint32_t rd(uint32_t a) { return *(volatile uint32_t *)(uintptr_t)a; }
static void wr(uint32_t a, uint32_t v) { *(volatile uint32_t *)(uintptr_t)a = v; }
#define POWER_OFF() km_power_switch_off()
#else
extern uint32_t rd(uint32_t a);
extern void wr(uint32_t a, uint32_t v);
extern int power_off(void);
#define POWER_OFF() power_off()
#endif

static void report(const k6_api_t *api, const char *tag, unsigned v) {
  char line[48], *p = line;
  int n;
  while (*tag) *p++ = *tag++;
  for (n = 12; n >= 0; n -= 4) *p++ = "0123456789abcdef"[(v >> n) & 15];
  *p = 0; api->say(line);
}
static int idle_rx(const k6_api_t *api) {
  uint16_t s = api->fd_read(0x30), pa = api->fd_read(0x36);
  /* RXON set; TXON, MICIN, PADRV and PABIAS clear; PACTL disabled. */
  return (s & 0x400fu) == 1u && pa != 0xffffu && !(pa & 0x0080u);
}
static int free_pin(void) {
  return !(rd(GPIOB) & PULL_MASK) && !(rd(RCC_APB2ENR) & TIM17EN)
    && (!(rd(RCC_AHBENR) & 1u) || !(rd(DMA_CCR1) & 1u));
}
int k6_main(const k6_api_t *api) {
  uint32_t pull;
  uint16_t r33, disabled, hi_and = 0xffffu, lo_and = 0xffffu;
  uint16_t hi_or = 0, lo_or = 0, stable;
  unsigned i, high, r;
  int ret = -5, changed = 0;
  if (api->level < 2 || api->fd_read(0x00) != 0x4829u) return -3;
  if (!free_pin() || !idle_rx(api)) return -4;
  if (api->key_down() || POWER_OFF()) return -2;
  pull = rd(PUPDR) & PULL_MASK;
  r33 = api->fd_read(0x33);
  if (r33 == 0xffffu) return -5;
  disabled = r33 | GP0_OEB;
  changed = 1;
  if (api->fd_write(0x33, disabled) || api->fd_read(0x33) != disabled) goto cleanup;
  for (i = 0; i < 16; ++i) {
    if (api->key_down() || POWER_OFF()) { ret = -2; goto cleanup; }
    if (!free_pin() || !idle_rx(api) || api->fd_read(0x33) != disabled) goto cleanup;
    high = i & 1u;
    /* Only internal weak pulls: 01 pull-up, 10 pull-down. */
    wr(PUPDR, (rd(PUPDR) & ~PULL_MASK) | ((high ? 1u : 2u) << 2));
    api->delay_us(2000);
    if (api->key_down() || POWER_OFF()) { ret = -2; goto cleanup; }
    if (((rd(IDR) >> 1) & 1u) != high) { ret = -6; goto cleanup; }
    r = api->fd_read(0x0a);
    if (high) { hi_and &= r; hi_or |= r; }
    else { lo_and &= r; lo_or |= r; }
  }
  stable = (hi_and & (uint16_t)~lo_or) | (lo_and & (uint16_t)~hi_or);
  report(api, "gp0loop high and=", hi_and);
  report(api, "gp0loop high or=", hi_or);
  report(api, "gp0loop low and=", lo_and);
  report(api, "gp0loop low or=", lo_or);
  report(api, "gp0loop correlated=", stable);
  ret = stable ? 1 : 0;
cleanup:
  /* Always restore the MCU pulls before the RFIC may drive GP0 again. */
  wr(PUPDR, (rd(PUPDR) & ~PULL_MASK) | pull);
  if (changed && (api->fd_write(0x33, r33) || api->fd_read(0x33) != r33)) ret = -7;
  if ((rd(PUPDR) & PULL_MASK) != pull) ret = -7;
  return ret;
}
