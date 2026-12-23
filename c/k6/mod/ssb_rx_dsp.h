/* A software USB/LSB receiver for the K6's 4.25 kHz IF: one IF sample in 48,000 times a second, one audio
 * sample out 8,000 times a second (the third method, Weaver's).
 *
 *   IF x  -> times a complex oscillator in the middle of the wanted sideband (IF +- 1.5 kHz)
 *         -> low-pass and 6:1 (sr_h1), low-pass at the sideband's edges (sr_h2): the other sideband goes here
 *         -> times a complex oscillator at 1.5 kHz, real part: audio, 300 to 2,700 Hz
 *         -> gain control: fast down, held, slow up
 *
 * The work for one audio sample is cut in SR_TURNS short calls (sr_work), so the IF is never kept waiting.
 * Integer only, for a Cortex-M0. The filters come from sim/k6if/ssb_rx_model.py. SPDX-License-Identifier: MIT */
#ifndef SSB_RX_DSP_H
#define SSB_RX_DSP_H
#include <stdint.h>
#include "ssb_rx_filters.h"        /* sr_h1[SR_N1 / 2], sr_h2[SR_N2 / 2]: the first halves, Q15 */

#define SR_R1 64u                  /* rings, powers of two, over SR_N1 and SR_N2 */
#define SR_R2 128u
#ifndef SR_TARGET
#define SR_TARGET 12000            /* audio peak the gain control aims for, of 32767 */
#endif
#ifndef SR_GAIN_MAX
#define SR_GAIN_MAX (4000u << 8)
#endif
#ifndef SR_HANG
#define SR_HANG 2400u              /* 0.3 s */
#endif

typedef struct {
  uint32_t ph1, inc1, ph2, inc2;   /* the two oscillators, 2^32 a turn */
  uint32_t n1, n2, at, turn;       /* the newest sample in each ring; where this round's first filter ends; its next part */
  int32_t acc, i, q;
  uint32_t gain, hang;             /* Q8 */
  uint32_t power, count;           /* of the filtered signal, before the gain control: magnitudes summed */
  int32_t out;                     /* the newest audio sample */
  int16_t sine[256];
  int16_t i1[SR_R1], q1[SR_R1], i2[SR_R2], q2[SR_R2];
} sr_t;

/* 2^32 / 48000 and / 8000, a Hz */
#define SR_INC48(hz) ((uint32_t)((int32_t)(hz) * 89478) + (uint32_t)((int32_t)(hz) * 31 / 64))
#define SR_INC8(hz) ((uint32_t)((int32_t)(hz) * 536871))

/* if_hz: where the dial frequency sits in the IF */
static void sr_tune(sr_t *s, int32_t if_hz, int lsb) {
  s->inc1 = SR_INC48(if_hz + (lsb ? -1500 : 1500));
  s->inc2 = SR_INC8(lsb ? -1500 : 1500);
}

static void sr_init(sr_t *s, int32_t if_hz, int lsb) {
  uint32_t k;
  int32_t a = 16384 << 8, b = 0;                         /* a rotation by 2 pi / 256, Q22 */
  for (k = 0; k < sizeof *s / 4; k++) ((volatile uint32_t *)(void *)s)[k] = 0;
  for (k = 0; k < 256; k++) {
    s->sine[k] = (int16_t)((b + 128) >> 8);
    /* sin and cos of 2 pi / 256 in Q15 (804.2, 32758.1), the 22-bit value split to fit 32 bits */
    int32_t a2 = (a >> 12) * 32758 / 8 + (((a & 4095) * 32758) >> 15) - ((b >> 12) * 804 / 8 + (((b & 4095) * 804) >> 15));
    int32_t b2 = (b >> 12) * 32758 / 8 + (((b & 4095) * 32758) >> 15) + ((a >> 12) * 804 / 8 + (((a & 4095) * 804) >> 15));
    a = a2, b = b2;
  }
  s->gain = 256u;
  sr_tune(s, if_hz, lsb);
}

/* k tap pairs of a symmetric filter over a ring: a goes up from the older sample, b down from the newer */
static int32_t sr_fir(const int16_t *ring, uint32_t mask, uint32_t a, uint32_t b, const int16_t *h, uint32_t k) {
  int32_t acc = 0;
  do acc += *h++ * (ring[a++ & mask] + ring[b-- & mask]);
  while (--k);
  return acc;
}

static inline int32_t sr_abs(int32_t v) { return v < 0 ? -v : v; }
static inline int32_t sr_clip(int32_t v) { return v > 32767 ? 32767 : v < -32768 ? -32768 : v; }

/* The audio sample whose filters are done: shift up, gain control. */
static void sr_audio(sr_t *s) {
  uint32_t p = s->ph2 >> 24, g = s->gain, m;
  int32_t v = ((s->i >> 15) * s->sine[(p + 64u) & 255u] - (s->q >> 15) * s->sine[p]) >> 14;   /* Re((i + jq) e^(j ph2)) */
  s->ph2 += s->inc2;
  v = sr_clip(v), m = (uint32_t)sr_abs(v);
  s->power += m, s->count++;
  s->out = sr_clip(g >= 65536u ? v * (int32_t)(g >> 8) : (v * (int32_t)g) >> 8);
  if (m * (g >> 4) > ((uint32_t)SR_TARGET << 4)) s->gain = g - (g >> 4), s->hang = SR_HANG;
  else if (s->hang) s->hang--;
  else if (g < SR_GAIN_MAX) s->gain = g + (g >> 10) + 1u;
}

/* One IF sample, full scale +-16000. After every sixth, sr_work() has SR_TURNS calls to make before the next sixth. */
static inline void sr_in(sr_t *s, int32_t x) {
  uint32_t p = s->ph1 >> 24, n = ++s->n1 & (SR_R1 - 1u);
  s->ph1 += s->inc1;
  x = x > 16000 ? 16000 : x < -16000 ? -16000 : x;
  s->i1[n] = (int16_t)((x * s->sine[(p + 64u) & 255u]) >> 13);
  s->q1[n] = (int16_t)((-x * s->sine[p]) >> 13);
}

/* The next part of an audio sample's work, about ten tap pairs. The turns: audio from the last round; I then Q
 * through the first filter; I then Q through the second. Nothing is left to do once turn reaches SR_TURNS. */
#define SR_PART1 (SR_N1 / 4u)
#define SR_PART2 (SR_N2 / 8u)
#define SR_TURNS 13u
static void sr_work(sr_t *s) {
  uint32_t t = s->turn, k;
  if (t >= SR_TURNS) return;
  s->turn = t + 1u;
  if (!t) { s->at = s->n1, sr_audio(s); return; }
  if (--t < 4u) {
    const int16_t *r = t & 2u ? s->q1 : s->i1;
    k = (t & 1u) * SR_PART1;
    s->acc = (t & 1u ? s->acc : 0) + sr_fir(r, SR_R1 - 1u, s->at - SR_N1 + 1u + k, s->at - k, sr_h1 + k, SR_PART1);
    if (t & 1u) (t & 2u ? s->q2 : s->i2)[s->n2 & (SR_R2 - 1u)] = (int16_t)sr_clip(s->acc >> 11);
    return;
  }
  t -= 4u, k = (t & 3u) * SR_PART2;
  s->acc = (k ? s->acc : 0) + sr_fir(t & 4u ? s->q2 : s->i2, SR_R2 - 1u, s->n2 - SR_N2 + 1u + k, s->n2 - k, sr_h2 + k, SR_PART2);
  if (t == 3u) s->i = s->acc;
  if (t == 7u) s->q = s->acc, s->n2++;
}
/* start the next round: call it after every sixth sr_in() */
static inline void sr_round(sr_t *s) { s->turn = 0; }

/* --- The IF from the gated timer (ssb_live_gate.h) ----------------------------------------------------
 * Two things made that reader noisy, and both are dealt with here.
 *
 * The IF is a 6.5 Mbit/s stream of ones and zeros. TIM3 times the ones to a CPU clock, and that rounding, a
 * few million times a second, is noise. Read while the stream is low, TIM3 holds a whole number of ones, 96 / 6.5
 * clocks each, plus a steady error from the comparator's edges: so round to whole ones, and track the rest.
 *
 * The converter pushes its own noise up in frequency, and one difference of the count per sample folds it back
 * down. So read SB_READS times a sample and take the difference of averages: a triangle, not a box. */
#define SB_BIT 3781                /* 96 / 6.5 clocks, times 256 */
#define SB_READS 4u
typedef struct {
  uint16_t a, t;
  int32_t bias;                    /* clocks a reading, times 256: start it at SB_BIAS * 256 */
  uint32_t sum, acc, was;          /* the stream's running sum in 1/8 clock, of four of them, and of the four before */
  uint32_t n, doubt;               /* readings; those near the middle of two whole bits */
} sb_t;
#ifndef SB_BIAS
#define SB_BIAS 5
#endif

/* a (TIM3) and t (TIM15), read with the stream low. 1 when that makes a sample for sr_in(), in *x */
static inline int sb_take(sb_t *b, uint16_t a, uint16_t t, int32_t *x) {
  int32_t v = (uint16_t)(a - b->a), dt = (uint16_t)(t - b->t), off = v > 7000 || dt > 7000;
  v = v * 256 - b->bias;
  int32_t k = (int32_t)(((uint32_t)v * 1109u + (1u << 21)) >> 22), r = v - k * SB_BIT;
  b->a = a, b->t = t;
  if (off) return 0;               /* the reader was held up: k would overflow and spoil the bias for good */
  b->bias += r >> 6;
  /* The rounding only knows the bias to a whole one: a strong signal could walk it to the next, and so on for good. */
  if (b->bias > SB_BIAS * 256 + SB_BIT / 2) b->bias = SB_BIAS * 256 + SB_BIT / 2;
  if (b->bias < SB_BIAS * 256 - SB_BIT / 2) b->bias = SB_BIAS * 256 - SB_BIT / 2;
  if (r > 1300 || r < -1300) b->doubt++;
  b->sum += (uint32_t)(((k * SB_BIT) >> 4) - 8 * dt);
  b->acc += b->sum;
  if (++b->n & (SB_READS - 1u)) return 0;
  *x = (int32_t)(b->acc - b->was) >> 2;
  b->was = b->acc, b->acc = 0;
  return 1;
}
#endif
