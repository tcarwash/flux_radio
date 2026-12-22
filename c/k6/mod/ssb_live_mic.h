/* Microphone samples for live SSB. The RFIC puts its mic converter's 1-bit stream on GP0
 * (REG_34 code 12), which reaches the MCU on PB1. The stream runs at 6.5 Mbit/s and one DMA
 * channel can only copy PB1 at about 5.7 M samples/s, which misses bits and folds the
 * converter's shaped noise into the voice band. Channels 1, 3 and 5 (TIM17, TIM16 and TIM1
 * updates) run in step, so together they sample two or three times faster. The rate wanders by a
 * few percent with bus load, so each slot's samples are divided by TIM17's clock, not by count.
 * No interrupt: call mic_pump() at least every 300 us. SPDX-License-Identifier: MIT */
#ifndef SSB_LIVE_MIC_H
#define SSB_LIVE_MIC_H
#include <stdint.h>

#ifndef MIC_CH
#define MIC_CH 3u        /* DMA channels at work, 1 to 3 */
#endif
#define MIC_RAW 2048u    /* one channel's ring, bytes, one PB1 sample each: about 360 us */
#define MIC_RINGS (MIC_RAW * MIC_CH)
#define MIC_GROUPS 128u  /* counts of 64 samples: about 1.4 ms */
#define MIC_GROUP 64u

typedef struct {
  uint32_t got;          /* samples counted so far, a multiple of MIC_GROUP */
  uint32_t at;           /* samples already turned into audio: the last slot's end */
  uint32_t cum;          /* ones in the groups before group gi */
  uint32_t gi;
  uint32_t lag;          /* most samples ever waiting: the ring holds MIC_RAW */
  int32_t dc;            /* Q8 */
  uint16_t t_pump, worst; /* TIM17 counts: the last pump, and the longest gap between two */
  uint8_t n[MIC_GROUPS];
} mic_t;

#define MIC_R32(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define TIM17_AT 0x40014800u
#define DMA1_AT 0x40020000u
#define MIC_TIM() ((uint16_t)MIC_R32(TIM17_AT + 0x24))
#define MIC_CNDTR() (MIC_R32(DMA1_AT + 0x0C) & 0xFFFFu)

/* Samples produced, given the ring's write place w: valid within one ring of the last pump. */
static inline uint32_t mic_total(const mic_t *m, uint32_t w) {
  return m->got + ((w - m->got) & (MIC_RAW - 1));
}

/* Count the whole groups waiting in the rings, at most `most` of them. */
static void mic_count(mic_t *m, const uint8_t *raw, uint32_t total, unsigned most) {
  if (total - m->got > m->lag) m->lag = total - m->got;
  while (total - m->got >= MIC_GROUP && most--) {
    const uint8_t *q = raw + (m->got & (MIC_RAW - 1));
    const uint32_t one = 0x02020202u;
    uint32_t a = 0, i;
    for (i = 0; i < MIC_CH; i++, q += MIC_RAW) {
      const volatile uint32_t *p = (const volatile uint32_t *)(const void *)q;
      a += p[0] & one, a += p[1] & one, a += p[2] & one, a += p[3] & one, a += p[4] & one, a += p[5] & one;
      a += p[6] & one, a += p[7] & one, a += p[8] & one, a += p[9] & one, a += p[10] & one;
      a += p[11] & one, a += p[12] & one, a += p[13] & one, a += p[14] & one, a += p[15] & one;
    }
    a >>= 1;
    a = (a & 0x00FF00FFu) + ((a >> 8) & 0x00FF00FFu);
    m->n[(m->got / MIC_GROUP) & (MIC_GROUPS - 1)] = (uint8_t)((a & 0xFFFF) + (a >> 16));
    m->got += MIC_GROUP;
  }
}

/* Ones before sample p, in 1/64 of a sample; p only moves forward. */
static uint32_t mic_ones(mic_t *m, uint32_t p) {
  while ((m->gi + 1) * MIC_GROUP <= p) m->cum += m->n[m->gi++ & (MIC_GROUPS - 1)];
  return m->cum * 64u + (uint32_t)m->n[m->gi & (MIC_GROUPS - 1)] * (p - m->gi * MIC_GROUP);
}

/* The slot that ends at sample `end` -> k audio samples, equally spaced in time. rk is 65536 / k.
 * The groups up to `end` must have been counted. */
static void mic_slot(mic_t *m, uint32_t end, int16_t *out, unsigned k, uint32_t rk) {
  uint32_t span = end - m->at, p = m->at, was = mic_ones(m, p);
  unsigned i;
  for (i = 1; i <= k; i++) {
    uint32_t q = i == k ? end : m->at + ((span * i * rk) >> 16), c = mic_ones(m, q);
    int32_t x = (int32_t)(2u * (c - was)) - (int32_t)((q - p) * 64u * MIC_CH);
    m->dc += (x * 256 - m->dc) >> 9;
    x -= m->dc >> 8;
    out[i - 1] = (int16_t)(x > 32767 ? 32767 : x < -32768 ? -32768 : x);
    p = q, was = c;
  }
  m->at = end;
}

#ifndef SSB_LIVE_HOST
static void mic_pump(mic_t *m, const uint8_t *raw, unsigned most) {
  uint16_t t = MIC_TIM(), gap = (uint16_t)(t - m->t_pump);
  if (gap > m->worst) m->worst = gap;
  mic_count(m, raw, mic_total(m, MIC_RAW - MIC_CNDTR()), most);
  m->t_pump = t;
}

/* TIM17 as a free 16 MHz clock and MIC_CH DMA channels on PB1. -1 if any of it is in use. */
#define MIC_CLOCKS (1u << 18 | (MIC_CH > 1 ? 1u << 17 : 0) | (MIC_CH > 2 ? 1u << 11 : 0))
static const uint32_t mic_tim[3] = {TIM17_AT, 0x40014400u, 0x40012C00u};
static void mic_stop(const uint32_t saved[2]) {
  unsigned i;
  for (i = 0; i < MIC_CH; i++) {
    uint32_t d = DMA1_AT + 0x08 + 40u * i;
    MIC_R32(d) = 0, MIC_R32(d + 4) = 0, MIC_R32(d + 8) = 0, MIC_R32(d + 12) = 0;
    MIC_R32(DMA1_AT + 0x04) = 0xFu << (8 * i);
    MIC_R32(mic_tim[i]) = 0, MIC_R32(mic_tim[i] + 0x0C) = 0, MIC_R32(mic_tim[i] + 0x28) = 0;
    MIC_R32(mic_tim[i] + 0x10) = 0;
  }
  MIC_R32(0x40021018u) = saved[1], MIC_R32(0x40021014u) = saved[0];
}

static int mic_start(mic_t *m, uint8_t *raw, uint32_t saved[2]) {
  unsigned i;
  saved[0] = MIC_R32(0x40021014u), saved[1] = MIC_R32(0x40021018u);
  if (saved[1] & MIC_CLOCKS) return -1;
  MIC_R32(0x40021014u) = saved[0] | 1u;
  MIC_R32(0x40021018u) = saved[1] | MIC_CLOCKS;
  for (i = 0; i < MIC_CH; i++)
    if (MIC_R32(DMA1_AT + 0x08 + 40u * i) & 1u) {
      MIC_R32(0x40021018u) = saved[1], MIC_R32(0x40021014u) = saved[0];
      return -1;
    }
  for (i = 0; i < sizeof *m / 4; i++) ((volatile uint32_t *)(void *)m)[i] = 0;
  for (i = MIC_CH; i > 0;) {             /* channel 1 last: its count is the one that is read */
    uint32_t t = mic_tim[--i], d = DMA1_AT + 0x08 + 40u * i;
    MIC_R32(t) = 0, MIC_R32(t + 0x28) = 5, MIC_R32(t + 0x2C) = 0xFFFF;
    MIC_R32(t + 0x14) = 1, MIC_R32(t + 0x10) = 0, MIC_R32(t + 0x0C) = 1u << 8, MIC_R32(t) = 1;
    MIC_R32(DMA1_AT + 0x04) = 0xFu << (8 * i);
    /* Count first: an address written before it gets the last run's progress added on. */
    MIC_R32(d + 4) = MIC_RAW;
    MIC_R32(d + 8) = 0x48000410u, MIC_R32(d + 12) = (uint32_t)(uintptr_t)(raw + MIC_RAW * i);
    MIC_R32(d) = (3u << 12) | (1u << 7) | (1u << 5) | 1u;
    MIC_R32(t + 0x14) = 1;               /* one update request starts a channel; it then runs flat out */
  }
  m->t_pump = MIC_TIM();
  return 0;
}
#endif
#endif
