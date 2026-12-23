/* The receive IF (GP0 code 13, 4.25 kHz here, PB1) captured two ways on the same radio, at stepped gains:
 *   g  a comparator gates TIM3 (ssb_live_gate.h), read every RT_STEP clocks on the exact clock
 *   r  the same count stored raw every RT_RAW clocks or so (for trying filters on the PC)
 *   (RT_SETS tries comparator thresholds and bits with "g" alone)
 *   d  DMA channel 1 reads the pin flat out, RT_N reads summed (as gp0cap does)
 * Prints "c <how> <gain> <clocks or kS/s> r=<rssi>" and base64 int16 samples. Receive only: it never
 * keys, and it puts back every register. RT_HZ is the frequency. SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#include "../k6_mod.h"
#include "ssb_live_gate.h"
#ifndef RT_HZ
#define RT_HZ 446000000u
#endif
#ifndef RT_STEP
#define RT_STEP 709u          /* 8 x IF at 96 MHz */
#endif
#ifndef RT_GP0
#define RT_GP0 13u
#endif
#ifndef RT_CAPS
#define RT_CAPS 2u            /* captures a gain and reader */
#endif
#ifndef RT_GAINS
#define RT_GAINS {0, 0x03ff, 0x03be, 0x033e}   /* 0: the AGC; else fixed (REG_7E bit 15) with this REG_13 */
#endif
#ifdef RT_WHOLE
#define RT_KIND 'w'          /* RT_SETS with whole() */
#else
#define RT_KIND 'g'
#endif
#define RT_N 64u
#define RING 1024u
#define TIM17 0x40014800u
#define DMA1 0x40020000u

static char *hex(char *p, uint32_t v, int n) {
  while (n--) *p++ = "0123456789abcdef"[v >> (4 * n) & 15];
  return p;
}

/* TIM3's count exactly at clock `at` of TIM15 (at least 60 clocks ahead) */
static __attribute__((noinline)) uint16_t at_clock(uint32_t at) {
  uint32_t t = GT_TIME + 0x24, a = GT_CNTR + 0x24, r, k;
  __asm volatile(
      "1: ldr %[r], [%[t]]\n subs %[r], %[at], %[r]\n uxth %[r], %[r]\n cmp %[r], #40\n bhi 1b\n"
      " movs %[k], #40\n subs %[k], %[k], %[r]\n lsls %[k], %[k], #1\n add pc, %[k]\n nop\n"
      " .rept 40\n nop\n .endr\n ldr %[r], [%[a]]\n"
      : [r] "=&l"(r), [k] "=&l"(k) : [t] "l"(t), [at] "l"(at), [a] "l"(a) : "cc");
  return (uint16_t)r;
}

static int gated(int16_t *out, uint32_t n, uint32_t dac, uint32_t bits) {
  gate_saved_t s;
  uint32_t i, at, m;
  uint16_t was, now;
  if (gate_start(&s)) return -7;
  GT(GT_COMP + 8) = dac, GT(GT_COMP) |= bits;
  for (i = 0; i < 20000; i++) __asm volatile("nop");
  __asm volatile("mrs %0, primask\n cpsid i" : "=l"(m));
  at = GT(GT_TIME + 0x24) + 200u;
  was = at_clock((uint16_t)at);
  for (i = 0; i < n; i++) {
    at += RT_STEP;
    now = at_clock((uint16_t)at);
    out[i] = (int16_t)(2 * (int)(uint16_t)(now - was) - (int)RT_STEP);
    was = now;
  }
  __asm volatile("msr primask, %0" :: "l"(m));
  gate_stop(&s);
  return 0;
}

#ifndef RT_SPIN
#define RT_SPIN 21            /* 4 clocks each: a reading about every 96 clocks (the total is reported) */
#endif
#define STR_(x) #x
#define STR(x) STR_(x)
static int raw(uint16_t *out, uint32_t n, uint32_t *clocks) {
  gate_saved_t s;
  uint32_t m, i, a = GT_CNTR + 0x24, v, end = (uint32_t)(uintptr_t)(out + n);
  uint16_t t0, t1;
  if (gate_start(&s)) return -7;
  for (i = 0; i < 20000; i++) __asm volatile("nop");
  __asm volatile("mrs %0, primask\n cpsid i" : "=l"(m));
  t0 = (uint16_t)GT(GT_TIME + 0x24);
  __asm volatile("1: ldr %[v], [%[a]]\n strh %[v], [%[o]]\n adds %[o], #2\n movs %[k], #" STR(RT_SPIN) "\n"
                 "2: subs %[k], #1\n bne 2b\n cmp %[o], %[e]\n bne 1b\n"
                 : [v] "=&l"(v), [k] "=&l"(i), [o] "+l"(out) : [a] "l"(a), [e] "l"(end) : "cc", "memory");
  t1 = (uint16_t)GT(GT_TIME + 0x24);
  __asm volatile("msr primask, %0" :: "l"(m));
  gate_stop(&s);
  *clocks = (uint16_t)(t1 - t0);               /* of n readings, modulo 65536 */
  return 0;
}

/* Pairs {TIM3, TIM15}, each taken while the stream is low (two readings agree), so TIM3 then holds whole runs
 * of ones only: a whole number of bits, 96 / 6.5 clocks each. At least RT_STEP clocks apart. */
static int whole(uint16_t *out, uint32_t n, uint32_t dac) {
  gate_saved_t s;
  uint32_t m, i, a = GT_CNTR + 0x24, t = GT_TIME + 0x24;
  uint16_t due;
  if (gate_start(&s)) return -7;
  GT(GT_COMP + 8) = dac;
  for (i = 0; i < 20000; i++) __asm volatile("nop");
  __asm volatile("mrs %0, primask\n cpsid i" : "=l"(m));
  due = (uint16_t)(GT(t) + 200u);
  for (i = 0; i + 1u < n; i += 2) {
    uint32_t x, y, z;
    while ((int16_t)(due - (uint16_t)GT(t)) > 0) {}
    __asm volatile("1: ldr %0, [%3]\n ldr %1, [%3]\n cmp %0, %1\n bne 1b\n ldr %2, [%4]\n"
                   : "=&l"(x), "=&l"(y), "=&l"(z) : "l"(a), "l"(t) : "cc");
    out[i] = (uint16_t)y, out[i + 1] = (uint16_t)z;
    due = (uint16_t)(due + RT_STEP);
  }
  __asm volatile("msr primask, %0" :: "l"(m));
  gate_stop(&s);
  return 0;
}

static int by_dma(uint8_t *ring, int16_t *out, uint32_t n, uint32_t *clocks) {
  uint32_t ahb = GT(0x40021014u), apb2 = GT(0x40021018u), laps = 0, last = 0, got = 0, i = 0, w, c0, c, cyc = 0;
  GT(0x40021014u) = ahb | 1u;
  if ((apb2 & 1u << 18) || (GT(DMA1 + 8) & 1u)) { GT(0x40021014u) = ahb; return -8; }
  GT(0x40021018u) = apb2 | 1u << 18;
  GT(DMA1 + 8) = 0, GT(DMA1 + 4) = 15;
  GT(DMA1 + 0x0C) = RING, GT(DMA1 + 0x10) = 0x48000410u, GT(DMA1 + 0x14) = (uint32_t)(uintptr_t)ring;
  GT(TIM17) = 0, GT(TIM17 + 0x28) = 0, GT(TIM17 + 0x2C) = 0xFFFF, GT(TIM17 + 0x14) = 1, GT(TIM17 + 0x10) = 0;
  GT(TIM17 + 0x0C) = 1u << 8, GT(TIM17) = 1;
  GT(DMA1 + 8) = 3u << 12 | 1u << 7 | 1u << 5 | 1u;
  c0 = GT(TIM17 + 0x24);
  while (i < n && cyc < 48000000u) {
    w = RING - (GT(DMA1 + 0x0C) & 0xFFFF);
    if (w < last) laps++;
    last = w;
    c = GT(TIM17 + 0x24), cyc += (uint16_t)(c - c0), c0 = c;
    if (laps * RING + w - got > RING - RT_N) { got = (laps * RING + w) & ~(RT_N - 1u); *clocks = 0; break; }
    if (laps * RING + w - got < RT_N) continue;
    {
      const uint32_t *p = (const uint32_t *)(void *)(ring + (got & (RING - 1u)));
      uint32_t acc = 0, k;
      for (k = 0; k < RT_N / 4u; k += 4)
        acc += (p[k] & 0x02020202u) + (p[k + 1] & 0x02020202u) + (p[k + 2] & 0x02020202u) + (p[k + 3] & 0x02020202u);
      acc >>= 1, acc = (acc & 0xFF00FFu) + (acc >> 8 & 0xFF00FFu);
      out[i++] = (int16_t)(2 * (int)((acc & 0xFFFF) + (acc >> 16)) - (int)RT_N);
    }
    got += RT_N;
  }
  if (i == n) *clocks = cyc;
  GT(TIM17) = 0, GT(TIM17 + 0x0C) = 0, GT(DMA1 + 8) = 0, GT(DMA1 + 4) = 15;
  GT(0x40021018u) = apb2, GT(0x40021014u) = ahb;
  return 0;
}

static void dump(const k6_api_t *a, const uint8_t *b, uint32_t n) {
  static const char t[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  char line[61], *p;
  uint32_t i, v;
  for (i = 0; i < n; i += 36) {
    uint32_t k;
    p = line, *p++ = 'y', *p++ = ' ', p = hex(p, i, 4), *p++ = ' ';
    for (k = i; k < i + 36 && k < n; k += 3) {
      v = (uint32_t)b[k] << 16 | (k + 1 < n ? (uint32_t)b[k + 1] << 8 : 0u) | (k + 2 < n ? b[k + 2] : 0u);
      *p++ = t[v >> 18], *p++ = t[v >> 12 & 63], *p++ = t[v >> 6 & 63], *p++ = t[v & 63];
    }
    *p = 0;
    a->say(line);
  }
}

int k6_main(const k6_api_t *a) {
  static const uint16_t gains[] = RT_GAINS;
  static const uint8_t regs[] = {0x73, 0x7e, 0x13, 0x34, 0x33, 0x3d};
  uint16_t s[6];
  uint32_t bytes = 0, n, i, g, how, clocks, home = a->rx_hz(), wide = a->fd_read(0x43) == 0x3028u;
  uint8_t *mem = a->scratch(&bytes);
  int16_t *out = (int16_t *)(void *)(mem + RING);
  char line[61], *p;
  int r = 0;
  if (a->abi != 1 || bytes < RING + 2048u) return -2;
  if (a->fd_read(0x30) != 0xbff1u) return -4;       /* not receiving */
  n = (bytes - RING) / 2u;
  if (n > 4096u) n = 4096u;
  for (i = 0; i < 6; i++) s[i] = a->fd_read(regs[i]);
  a->fd_write(0x73, s[0] | 0x10u);                 /* no AFC: it chases a steady tone */
  a->fd_write(0x3d, 0x2aabu);
  a->tune(RT_HZ, 0);
  a->fd_write(0x34, (uint16_t)((s[3] & ~15u) | RT_GP0));
  if (a->fd_write(0x33, s[4] & ~0x0100u)) { r = -5; goto out; }
#ifdef RT_SETS
  static const uint16_t sets[][2] = {RT_SETS};      /* {threshold, extra comparator bits}: "g" only, tagged with both */
  a->fd_write(0x7e, (uint16_t)((s[1] & 0x0fffu) | 0xb000u)), a->fd_write(0x13, gains[0]);
  a->delay_us(60000);
  for (g = 0; g < RT_CAPS * (sizeof sets / sizeof sets[0]); g++) {
    const uint16_t *q = sets[g / RT_CAPS];
    if (a->key_down()) { r = -3; goto out; }
#ifdef RT_WHOLE
    r = whole((uint16_t *)out, n, q[0]);
#else
    r = gated(out, n, q[0], q[1]);
#endif
    if (r) goto out;
    p = line, *p++ = 'c', *p++ = ' ', *p++ = RT_KIND, *p++ = ' ', p = hex(p, q[1], 4), p = hex(p, q[0], 2), *p++ = ' ';
    p = hex(p, RT_STEP, 8), *p++ = ' ', p = hex(p, n, 4), *p++ = ' ', p = hex(p, a->fd_read(0x67) & 0x1ffu, 3);
    *p = 0, a->say(line);
    dump(a, (const uint8_t *)out, 2 * n);
  }
  goto out;
#endif
  for (g = 0; g < sizeof gains / sizeof gains[0]; g++) {
    if (gains[g]) {
      a->fd_write(0x7e, (uint16_t)((s[1] & 0x0fffu) | 0xb000u));
      a->fd_write(0x13, gains[g]);
    } else {
      a->fd_write(0x13, s[2]), a->fd_write(0x7e, s[1]);
    }
    a->delay_us(60000);
    for (how = 0; how < 3 * RT_CAPS; how++) {
      uint32_t rssi = a->fd_read(0x67) & 0x1ffu;
      if (a->key_down()) { r = -3; goto out; }
      clocks = RT_STEP;
      const uint32_t kind = how % 3u;
      r = kind == 2u ? by_dma(mem, out, n, &clocks) : kind ? raw((uint16_t *)out, n, &clocks) : gated(out, n, GT_DAC, 0);
      if (r) goto out;
      p = line, *p++ = 'c', *p++ = ' ', *p++ = "grd"[kind], *p++ = ' ';
      p = hex(p, gains[g], 4), *p++ = ' ', p = hex(p, clocks, 8), *p++ = ' ', p = hex(p, n, 4), *p++ = ' ', p = hex(p, rssi, 3);
      *p = 0, a->say(line);
      dump(a, (const uint8_t *)out, 2 * n);
    }
  }
out:
  for (i = 6; i--;) a->fd_write(regs[i], s[i]);
  a->tune(home, wide);
  return r;
}
