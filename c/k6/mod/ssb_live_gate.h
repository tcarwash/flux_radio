/* Microphone samples for live SSB, timed by hardware: no DMA, no RAM, no interrupt.
 *
 * REG_34 code 12 puts the mic converter's 1-bit stream (6.5 Mbit/s) on GP0, which is PB1. The KD32F328
 * has analog comparators, and one of them can see PB1 and gate a timer inside the chip. The timer then
 * counts CPU clocks while the stream is high, so no bit is ever missed or taken twice, which is what
 * made the hiss of every reader that sampled the pin.
 *
 *   comparator 1, input 4 = PB1, against the internal DAC; output 1 = TIM1 input 1, output 3 = TIM3's
 *   comparator 2, input 3 = PB1;                           output 2 = TIM1's,        output 6 = TIM3's
 *
 * TIM3 counts the high time and TIM15 runs free, for the time; both are read in one go, so it does not
 * matter when. The DAC's level sets the balance of rising
 * and falling delay: a wrong one adds a little of the stream's edge density, which is distortion.
 * Found by probing (ssb_mic_probe.c); no datasheet was at hand. SPDX-License-Identifier: MIT */
#ifndef SSB_LIVE_GATE_H
#define SSB_LIVE_GATE_H
#include <stdint.h>

#define GT(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define GT_CNTR 0x40000400u      /* TIM3 */
#define GT_TIME 0x40014000u      /* TIM15 */
#define GT_RCC 0x40021000u
#define GT_COMP 0x4001001Cu
#ifndef GT_DAC
#define GT_DAC 112u              /* of 127, of the 3.3 V supply: the cleanest of 48 to 118 on the bench K6 */
#endif

typedef struct { uint32_t apb1, apb2, mode, pull; } gate_saved_t;
typedef struct { uint16_t t, a; } gate_t;

/* the stream's sum between two reads, in half clocks: plus or minus the time when it is all ones or zeros */
static inline int32_t gate_sum(gate_t from, gate_t to) {
  return 2 * (int32_t)(uint16_t)(to.a - from.a) - (int32_t)(uint16_t)(to.t - from.t);
}

#ifndef SSB_LIVE_HOST
static inline gate_t gate_read(void) {
  volatile uint32_t *t = &GT(GT_TIME + 0x24), *a = &GT(GT_CNTR + 0x24);
  uint32_t m, x, y;
  gate_t r;
  __asm volatile("mrs %0, primask\n cpsid i\n ldr %1, [%3]\n ldr %2, [%4]\n msr primask, %0"
                 : "=&l"(m), "=&l"(x), "=&l"(y) : "l"(t), "l"(a) : "memory");
  r.t = (uint16_t)x, r.a = (uint16_t)y;
  return r;
}

static void gate_stop(const gate_saved_t *s) {
  GT(GT_COMP) = 0, GT(GT_COMP + 4) = 0, GT(GT_COMP + 8) = 0;
  GT(GT_RCC + 0x0C) |= 1u << 16, GT(GT_RCC + 0x0C) &= ~(1u << 16);
  GT(GT_RCC + 0x10) |= 2u, GT(GT_RCC + 0x10) &= ~2u;
  GT(0x48000400u) = (GT(0x48000400u) & ~0xCu) | (s->mode & 0xCu), GT(0x4800040Cu) = s->pull;
  GT(GT_RCC + 0x18) = s->apb2, GT(GT_RCC + 0x1C) = s->apb1;
}
/* -1: a timer is in use */
static int gate_start(gate_saved_t *s) {
  s->apb1 = GT(GT_RCC + 0x1C), s->apb2 = GT(GT_RCC + 0x18), s->mode = GT(0x48000400u), s->pull = GT(0x4800040Cu);
  if ((s->apb1 & 2u) || (s->apb2 & 1u << 16)) return -1;
  GT(GT_RCC + 0x18) = s->apb2 | 1u << 16 | 1u, GT(GT_RCC + 0x1C) = s->apb1 | 2u;
  GT(GT_COMP + 4) = 1u, GT(GT_COMP + 8) = GT_DAC;
#ifndef GT_DIGITAL
  GT(0x4800040Cu) = s->pull & ~0xCu;                      /* PB1 analog, no pull */
  GT(0x48000400u) = s->mode | 0xCu;
#endif
  GT(GT_COMP) = 1u | 4u << 1 | 3u << 9;
  GT(GT_CNTR + 0x2C) = 0xFFFF, GT(GT_TIME + 0x2C) = 0xFFFF;
  GT(GT_CNTR + 0x18) = 1u, GT(GT_CNTR + 0x08) = 5u << 4 | 5u;
  GT(GT_TIME) = 1, GT(GT_CNTR) = 1;
  return 0;
}
#endif

#ifdef GT_STEP
/* The transmitter's side: a sample every GT_STEP clocks, taken by whoever calls gate_poll() last before it
 * is due. Call it at least every GT_SPIN clocks; it waits out what is left, so samples sit exactly. */
#ifndef GT_SPIN
#define GT_SPIN 700u
#endif
#define GT_RING 16u
typedef struct {
  gate_t last;
  uint32_t n;                /* samples so far */
  int32_t dc;
  uint16_t next, worst;      /* when the next one is due; how late the latest was, in clocks */
  int16_t out[GT_RING];
} gate_mic_t;

#ifndef GT_SMALL                 /* GT_SMALL: a short series instead of this division */
/* Exact unsigned floor(num / den) without __aeabi_uidiv (-nostdlib Thumb-1). */
static uint32_t gate_udiv(uint32_t num, uint32_t den) {
  uint32_t q = 0, bit = 1;
  while ((den & 0x80000000u) == 0 && den < num) den <<= 1, bit <<= 1;
  while (bit) {
    if (num >= den) num -= den, q |= bit;
    den >>= 1, bit >>= 1;
  }
  return q;
}
#endif

/* Fold one timer reading into the ring, normalized to GT_STEP clocks so a late sample does not
 * turn the comparator's DC offset or amplitude into a click. A short catch-up window (< GT_STEP/2)
 * repeats the previous normalized sample and leaves g->last alone so no bits are dropped or boosted. */
static inline void gate_take(gate_mic_t *g, gate_t now) {
  uint16_t dt = (uint16_t)(now.t - g->last.t);
  g->next = (uint16_t)(g->next + GT_STEP);
  if (dt < GT_STEP / 2u) {
    int16_t prev = g->n ? g->out[(g->n - 1u) & (GT_RING - 1u)] : 0;
    g->out[g->n++ & (GT_RING - 1u)] = prev;
    return;
  }
  int32_t s = gate_sum(g->last, now), e = (int32_t)GT_STEP - (int32_t)dt, x;
#ifndef GT_SMALL
  if (e < -64 || e > 64) {
    uint32_t mag = (uint32_t)(s < 0 ? -s : s);
    uint32_t q = gate_udiv(mag * (uint32_t)(GT_STEP * (uint32_t)GT_GAIN) + (dt >> 1), dt);
    x = s < 0 ? -(int32_t)q : (int32_t)q;
  } else
#endif
  {
    int32_t c = (e * (int32_t)(((1u << 24) + GT_STEP / 2u) / GT_STEP)) >> 8;
#ifdef GT_SMALL                  /* 1 / (1 - u) = (1 + u)(1 + u^2)(1 + u^4)..., good to 1 % up to 0.8 step late */
    uint32_t k = 5, u;
    x = 2 * s;
    do {
      x += (x * c + 32768) >> 16;
      u = (uint32_t)(c < 0 ? -c : c);
      c = (int32_t)((u * u) >> 16);
    } while (--k && c);
    x = x * GT_GAIN >> 1;
#else
    x = s * GT_GAIN;
    x += (x * c + 32768) >> 16;
#endif
  }
  g->last = now;
  g->dc += (x * 256 - g->dc) >> 9;
  x -= g->dc >> 8;
  g->out[g->n++ & (GT_RING - 1u)] = (int16_t)(x > 32767 ? 32767 : x < -32768 ? -32768 : x);
}

#ifndef SSB_LIVE_HOST
static inline uint16_t gate_now(void) { return (uint16_t)GT(GT_TIME + 0x24); }
static __attribute__((noinline)) void gate_poll(gate_mic_t *g) {
  int16_t left = (int16_t)(g->next - gate_now());
  if (left > (int16_t)GT_SPIN) return;
  if (left < 0 && (uint16_t)-left > g->worst) g->worst = (uint16_t)-left;
  while ((int16_t)(g->next - gate_now()) > 8) {}
  gate_take(g, gate_read());
}
#endif
#endif
#endif
