/* Microphone samples for live SSB, from the exact time of every edge of the RFIC's 1-bit mic
 * stream (REG_34 code 12 on GP0, which reaches the MCU on PB1).
 *
 * Reading PB1 again and again misses and repeats bits, because nothing locks the reads to the
 * stream's 6.5 MHz clock, and that folds the converter's shaped noise into the voice. Here TIM3
 * captures every falling edge on channel 3 and every rising edge on channel 4, in 96 MHz counts.
 * Each rise asks DMA channel 3 for a burst of two through TIM3_DMAR: the fall before it, then the
 * rise. The time spent low is the sum of rises less the sum of falls, so no bit can be missed, and
 * it costs one short sum instead of counting every bit.
 *
 * It is no quieter than ssb_live_mic.h: the noise is in the stream. Kept for measuring that.
 *
 * Only a DMAR access ends a DMA request on this MCU: a channel that reads GPIOB, or a capture
 * register directly, runs flat out whatever its timer does.
 *
 * TIM3 wraps at 65535, so times add up in ones' complement style. No interrupt: call edge_pump()
 * at least every 300 us. SPDX-License-Identifier: MIT */
#ifndef SSB_LIVE_EDGE_H
#define SSB_LIVE_EDGE_H
#include <stdint.h>

#ifndef EDGE_N
#define EDGE_N 1024u         /* pairs in the ring, a fall and the rise after it: about 600 us */
#endif
#define EDGE_RINGS (EDGE_N * 4u)
#define EDGE_GROUP 16u
#define EDGE_MOD 65535u
#ifndef EDGE_AUDIO
#define EDGE_AUDIO 6400u     /* counts per audio sample: 15 kHz */
#endif
#define EDGE_OUT 32u

typedef struct {
  uint32_t got;              /* pairs summed so far, a multiple of EDGE_GROUP */
  uint32_t lag;              /* most pairs ever waiting: the ring holds EDGE_N */
  uint32_t made;             /* audio samples so far */
  int32_t acc;               /* high less low time since the last audio sample ended */
  int32_t dc;                /* Q8 */
  uint32_t next;             /* when the next audio sample ends */
  int16_t out[EDGE_OUT];     /* sample i is out[i % EDGE_OUT] */
} edge_t;

/* a - b on the 65535 circle */
static inline uint32_t edge_gap(uint32_t a, uint32_t b) { return a >= b ? a - b : a + EDGE_MOD - b; }
static inline uint32_t edge_fold(uint32_t v) {
  v = (v & 0xFFFFu) + (v >> 16);
  v = (v & 0xFFFFu) + (v >> 16);
  return v == EDGE_MOD ? 0 : v;
}
/* rises less falls over one group */
static inline uint32_t edge_low(const volatile uint32_t *p) {
  uint32_t fall = 0, rise = 0, w;
#define EDGE_W(i) w = p[i], fall += w & 0xFFFFu, rise += w >> 16
  EDGE_W(0); EDGE_W(1); EDGE_W(2); EDGE_W(3); EDGE_W(4); EDGE_W(5); EDGE_W(6); EDGE_W(7);
  EDGE_W(8); EDGE_W(9); EDGE_W(10); EDGE_W(11); EDGE_W(12); EDGE_W(13); EDGE_W(14); EDGE_W(15);
#undef EDGE_W
  return edge_gap(edge_fold(rise), edge_fold(fall));
}

static void edge_emit(edge_t *m, int32_t x) {
  x *= 8;
  m->dc += (x * 256 - m->dc) >> 9;
  x -= m->dc >> 8;
  m->out[m->made++ % EDGE_OUT] = (int16_t)(x > 32767 ? 32767 : x < -32768 ? -32768 : x);
  m->next += EDGE_AUDIO;
  if (m->next >= EDGE_MOD) m->next -= EDGE_MOD;
}

/* w: pairs written so far, modulo the ring. Sums at most `most` groups. */
static void edge_take(edge_t *m, const volatile uint32_t *ring, uint32_t w, unsigned most) {
  uint32_t n = (w - m->got) & (EDGE_N - 1);
  if (n > m->lag) m->lag = n;
  /* pair i lasts from its fall to the next pair's fall */
  for (; n > EDGE_GROUP && most; n -= EDGE_GROUP, most--) {
    uint32_t at = m->got & (EDGE_N - 1), t = ring[at] & 0xFFFFu;
    uint32_t dt = edge_gap(ring[(at + EDGE_GROUP) & (EDGE_N - 1)] & 0xFFFFu, t), to = edge_gap(m->next, t);
    int32_t x = (int32_t)dt - 2 * (int32_t)edge_low(ring + at);
    if (to < dt) {                               /* an audio sample ends in this group: find exactly where */
      uint32_t i, low = 0;
      int32_t part;
      for (i = 0; i < EDGE_GROUP; i++) {
        uint32_t p = ring[at + i], f = edge_gap(p & 0xFFFFu, t), l = edge_gap(p >> 16, p & 0xFFFFu);
        if (f >= to) break;
        low += to - f < l ? to - f : l;
      }
      part = (int32_t)to - 2 * (int32_t)low;
      edge_emit(m, m->acc + part);
      m->acc = -part;
    }
    m->acc += x;
    m->got += EDGE_GROUP;
  }
}

#ifndef SSB_LIVE_HOST
#define EDGE_R32(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define TIM3_AT 0x40000400u
#define EDGE_DMA3 0x40020030u
#define EDGE_NOW() EDGE_R32(TIM3_AT + 0x24)      /* 0 to 65534, 96 MHz */

#define EDGE_RESET() (EDGE_R32(0x40021010u) |= 2u, EDGE_R32(0x40021010u) &= ~2u)

static void edge_pump(edge_t *m, const uint32_t *ring, unsigned most) {
  edge_take(m, ring, (EDGE_N * 2u - (EDGE_R32(EDGE_DMA3 + 4) & 0xFFFFu)) >> 1, most);
}

static void edge_stop(const uint32_t saved[4]) {
  EDGE_R32(TIM3_AT + 0x0C) = 0;
  EDGE_R32(EDGE_DMA3) = 0, EDGE_R32(0x40020004u) = 0xF00u;
  EDGE_R32(0x48000400u) = saved[2], EDGE_R32(0x48000420u) = saved[3];
  EDGE_RESET();
  EDGE_R32(0x4002101Cu) = saved[1], EDGE_R32(0x40021014u) = saved[0];
}

/* -1: TIM3 or DMA channel 3 is in use. -2: no edges. ring: EDGE_N words. */
static int edge_start(edge_t *m, uint32_t *ring, uint32_t saved[4]) {
  uint32_t i;
  saved[0] = EDGE_R32(0x40021014u), saved[1] = EDGE_R32(0x4002101Cu);
  saved[2] = EDGE_R32(0x48000400u), saved[3] = EDGE_R32(0x48000420u);
  if (saved[1] & 2u) return -1;
  EDGE_R32(0x40021014u) = saved[0] | 1u;
  EDGE_R32(0x4002101Cu) = saved[1] | 2u;
  if (EDGE_R32(EDGE_DMA3) & 1u) {
    EDGE_R32(0x4002101Cu) = saved[1], EDGE_R32(0x40021014u) = saved[0];
    return -1;
  }
  for (i = 0; i < sizeof *m / 4; i++) ((volatile uint32_t *)(void *)m)[i] = 0;
  /* TIM16 shares DMA channel 3 and leaves its request standing after ssb_live_mic.h */
  EDGE_R32(0x4002100Cu) |= 1u << 17, EDGE_R32(0x4002100Cu) &= ~(1u << 17);
  EDGE_RESET();                                  /* a half-done DMAR burst survives everything else */
  EDGE_R32(TIM3_AT) = 0, EDGE_R32(TIM3_AT + 0x28) = 0, EDGE_R32(TIM3_AT + 0x2C) = EDGE_MOD - 1u;
  EDGE_R32(TIM3_AT + 0x20) = 0, EDGE_R32(TIM3_AT + 0x14) = 1;
  EDGE_R32(TIM3_AT + 0x1C) = 0x0102u;            /* both captures listen to channel 4's pin */
  EDGE_R32(TIM3_AT + 0x48) = 1u << 8 | 0x3Cu / 4u; /* DMAR: two registers from CCR3 */
  EDGE_R32(0x48000420u) = (saved[3] & ~0xF0u) | 0x10u; /* PB1 is TIM3 channel 4, an input */
  EDGE_R32(0x48000400u) = (saved[2] & ~0xCu) | 8u;
  EDGE_R32(0x40020004u) = 0xF00u;
  EDGE_R32(EDGE_DMA3 + 8) = TIM3_AT + 0x4Cu;
  /* Count first: an address written before it gets the last run's progress added on */
  EDGE_R32(EDGE_DMA3 + 4) = EDGE_N * 2u;
  EDGE_R32(EDGE_DMA3 + 12) = (uint32_t)(uintptr_t)ring;
  EDGE_R32(EDGE_DMA3) = (3u << 12) | (1u << 10) | (1u << 8) | (1u << 7) | (1u << 5) | 1u;
  EDGE_R32(TIM3_AT + 0x10) = 0;
  EDGE_R32(TIM3_AT + 0x0C) = 0x1000u;
  EDGE_R32(TIM3_AT) = 1;
  EDGE_R32(TIM3_AT + 0x20) = 0x1300u;            /* channel 3 falling, channel 4 rising */
  for (i = 0; EDGE_R32(EDGE_DMA3 + 4) > EDGE_N * 2u - 66u; i++)
    if (i > 4000u) { edge_stop(saved); return -2; }
  m->got = 32;                                   /* the first few pairs are not edges */
  m->next = (((volatile uint32_t *)ring)[32] & 0xFFFFu) + EDGE_AUDIO;
  if (m->next >= EDGE_MOD) m->next -= EDGE_MOD;
  return 0;
}
#endif
#endif
