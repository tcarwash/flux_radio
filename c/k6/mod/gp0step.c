/* GP0/PB1 weak-pull response characterization; receive-only.
 *
 * This is an input-sensing experiment, NOT an RF modulation generator:
 * never drives MCU PB1 as an output, toggles PA/PTT, or enables CDCSS.
 * REG_0A[0] is confirmed as the digital GP0 input on the physical
 * FD6818B; REG_51[14] CDCSS source remains UNPROVEN.
 *
 * The radio's regular GP0 output is disabled before changing the MCU's
 * weak pull-up/down, and restored after the pulls return to baseline.
 * SPDX-License-Identifier: MIT
 */
#define K6_MODULE_LEVEL 2
#include "../k6_mod.h"
K6_MODULE_NAME("GP0 STEP");

#define GPIOB 0x48000400u
#define MODER GPIOB
#define PUPDR (GPIOB + 0x0cu)
#define IDR   (GPIOB + 0x10u)
#define PULL_MASK (3u << 2)
#define GPIO0_OUTPUT_DISABLE 0x0100u
#define RCC_AHBENR 0x40021014u
#define RCC_APB2ENR 0x40021018u
#define DMA_CCR1 0x40020008u
#define TIM17EN (1u << 18)
#define STEPS 24u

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

static void report(const k6_api_t *api, const char *tag, unsigned a, unsigned b, unsigned c) {
  char line[64], *p = line;
  int n, i;
  unsigned v[3] = {a,b,c};
  while (*tag) *p++ = *tag++;
  for (i=0; i<3; ++i) {
    if (i) *p++ = ' ';
    for (n=12; n>=0; n-=4) *p++ = "0123456789abcdef"[(v[i] >> n) & 15];
  }
  *p=0;
  api->say(line);
}
static int idle_rx(const k6_api_t *api) {
  uint16_t s=api->fd_read(0x30), pa=api->fd_read(0x36);
  return (s & 0x400fu)==1u && pa!=0xffffu && !(pa&0x0080u);
}
static int unowned(void) {
  return !(rd(MODER) & PULL_MASK) && !(rd(RCC_APB2ENR) & TIM17EN)
      && (!(rd(RCC_AHBENR)&1u) || !(rd(DMA_CCR1)&1u));
}
static int abort_requested(const k6_api_t *api) {
  return api->key_down() || POWER_OFF();
}
int k6_main(const k6_api_t *api) {
  static const uint16_t periods[] = {2000,1000,500,250,125,64,32};
  unsigned i, j, high, gpio_errors, pin_errors, total_errors=0, total=0;
  uint32_t start_ms, elapsed_ms;
  uint16_t original, disabled, r34, r51, sample;
  uint32_t pulls;
  int ret=-5, changed=0, pulls_changed=0;
  if (api->level<2 || api->fd_read(0x00)!=0x4829u) return -3;
  if (!unowned() || !idle_rx(api)) return -4;
  if (abort_requested(api)) return -2;
  pulls=rd(PUPDR) & PULL_MASK;
  original=api->fd_read(0x33);
  r34=api->fd_read(0x34);
  r51=api->fd_read(0x51);
  if (original==0xffffu || r34==0xffffu || r51==0xffffu) return -5;
  disabled=(uint16_t)(original | GPIO0_OUTPUT_DISABLE);
  changed=1;
  if (api->fd_write(0x33,disabled) || api->fd_read(0x33)!=disabled) goto cleanup;
  for (i=0; i<sizeof periods/sizeof periods[0]; ++i) {
    pin_errors=gpio_errors=0;
    start_ms=api->ms();
    for (j=0; j<STEPS; ++j) {
      if (abort_requested(api)) { ret=-2; goto cleanup; }
      if (!unowned() || !idle_rx(api)
          || api->fd_read(0x33)!=disabled
          || api->fd_read(0x34)!=r34 || api->fd_read(0x51)!=r51) goto cleanup;
      high=j & 1u;
      wr(PUPDR,(rd(PUPDR) & ~PULL_MASK) | ((high ? 1u : 2u)<<2));
      pulls_changed=1;
      api->delay_us(periods[i]);
      if (abort_requested(api)) {ret=-2;goto cleanup;}
      if (((rd(IDR)>>1)&1u)!=high) ++pin_errors;
      sample=api->fd_read(0x0a);
      if (((sample>>0)&1u)!=high) ++gpio_errors;
      if (pin_errors || gpio_errors) {
        /* A mismatched GPIO can be settling, but never keep driving
         * an uncertain pin. Record the count and stop this period. */
        break;
      }
    }
    elapsed_ms=api->ms()-start_ms;
    total+=j + (j<STEPS);
    total_errors+=gpio_errors+pin_errors;
    report(api,"gp0step dt,steps,pin=",periods[i],j+(j<STEPS),pin_errors);
    report(api,"gp0step dt,gpio,ms=",periods[i],gpio_errors,elapsed_ms);
    if (pin_errors || gpio_errors) {
      ret=pin_errors ? -6 : 0;
      goto cleanup;
    }
  }
  ret=1; /* All 168 commanded levels matched PB1 and REG_0A[0]. */
cleanup:
  /* Restore weak input pulls before re-enabling any RFIC output. */
  if (pulls_changed) wr(PUPDR,(rd(PUPDR)&~PULL_MASK)|pulls);
  if (changed && (api->fd_write(0x33,original)
                  || api->fd_read(0x33)!=original)) ret=-7;
  if (pulls_changed && (rd(PUPDR)&PULL_MASK)!=pulls) ret=-7;
  if (changed && (api->fd_read(0x34)!=r34 || api->fd_read(0x51)!=r51)) ret=-7;
  report(api,"gp0step summary=",total,total_errors,(unsigned)(uint16_t)ret);
  return ret;
}
