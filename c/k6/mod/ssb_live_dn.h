/* Hiss suppression for live SSB, ahead of ssb_live_dsp.h: turns each 62.5 Hz band down while it holds
 * only the mic input's steady noise. Works at 8 kHz inside, on 128-point frames every 64 samples (8 ms), noise
 * found as each band's lowest level over the last 1 to 2 s, a decision-directed Wiener gain. Fixed
 * point, no divides. The work of a frame is spread over DN_JOBS calls, one a slot of 4 samples, so
 * the voice comes out 24 ms late. Include after ssb_live_dsp.h (sl_level). SPDX-License-Identifier: MIT */
#ifndef SSB_LIVE_DN_H
#define SSB_LIVE_DN_H
#include <stdint.h>

/* Out of line, for size: a module has 7 KB. */
#define DN_CALL static __attribute__((noinline))
#ifndef DN_FLOOR
#define DN_FLOOR (-10 * 256)     /* most a band is turned down, Q8 dB */
#endif
#ifndef DN_MOST
#define DN_MOST (48 * 256)       /* low-band noise ceiling (188 Hz), Q8 dB, so held vowels are not taken for noise */
#endif
#ifndef DN_TILT
#define DN_TILT 20               /* Q8 dB a band: with the PA off the bench K6's mic hiss is 46 dB low in the band, 3 to 4 dB more at the top */
#endif
#ifndef DN_BIAS
#define DN_BIAS 922              /* noise power above the smoothed minimum, Q8 dB; fits white noise */
#endif
#ifndef SL_POLL
#define SL_POLL(mic) (void)(mic) /* called every few microseconds, to keep the mic's samples on time */
#endif
#define DN_K 4u                  /* samples a call */
#define DN_LO 3u                 /* bands kept: 188 Hz to 3 kHz */
#define DN_HI 48u
#define DN_BANDS (DN_HI - DN_LO + 1u)
#define DN_KEEP 125u             /* frames a minimum is gathered over, twice */
#define DN_JOBS 27u
#define DN_TOP (40 * 256)

typedef struct {
  uint32_t n, start, job, frames, kept, peak, old;
  int32_t shift;
  void *mic;                     /* for SL_POLL */
  int32_t z[128];                /* 64 complex values, real first */
  int16_t in[16];                /* 16 kHz, newest last */
  int16_t x[256], out[2][64], tail[64];
  uint32_t mag[DN_BANDS];        /* smoothed magnitude, Q6 */
  uint32_t snr[DN_BANDS];        /* last frame's cleaned level over the noise, Q8 power ratio */
  int16_t low[DN_BANDS], was[DN_BANDS]; /* lowest level of this and the last DN_KEEP frames, Q8 dB */
  int16_t sin[256];              /* a whole turn, Q14 */
} dn_t;

/* 10^(v / 20), Q14, for v up to 40 dB in Q8; 0.2 % at worst */
DN_CALL uint32_t dn_ratio(int32_t v) {
  uint32_t e, r;
  v += 14 * 1541;                          /* counted from -84 dB, to stay positive */
  if (v < 0) return 0;
  e = ((uint32_t)v * 2721u) >> 22;         /* whole 6 dB steps, never one too many */
  r = (((uint32_t)v - e * 1541u) * 43536u) >> 16;
  r = 16384u + ((r * (10757u + ((r * 5627u) >> 10))) >> 10);
  return e > 14u ? r << (e - 14u) : r >> (14u - e);
}

/* The 32 butterflies of a stage whose pairs are 1 << log apart. The first one also puts the values in bit-reversed
 * order. On the way there each stage is halved. */
DN_CALL void dn_stage(dn_t *d, uint32_t log, uint32_t back) {
  uint32_t b, i, m, r = 0, half = 1u << log, sh = 1u - back; /* r: b with its bits reversed */
  if (!log)
    for (b = 0; b < 64; b++) {
      if (!(b & 7u)) SL_POLL(d->mic);
      if (r > b)
        for (i = 0; i < 2; i++) {
          int32_t t = d->z[2u * b + i];
          d->z[2u * b + i] = d->z[2u * r + i], d->z[2u * r + i] = t;
        }
      for (m = 32; r & m; m >>= 1) r ^= m;
      r |= m;
    }
  for (b = 0; b < 32; b++) {
    uint32_t k = b & (half - 1u), a = (k << 7) >> log;
    int32_t *u = d->z + 2u * (2u * (b - k) + k), *w = u + 2u * half;
    int32_t c = d->sin[a + 64u], s = d->sin[a], p, q, x = u[0] + (int32_t)sh, y = u[1] + (int32_t)sh;
    if (!(b & 7u)) SL_POLL(d->mic);
    if (back) s = -s;
    p = (w[0] * c + w[1] * s + 8192) >> 14, q = (w[1] * c - w[0] * s + 8192) >> 14;
    u[0] = (x + p) >> sh, u[1] = (y + q) >> sh;
    w[0] = (x - p) >> sh, w[1] = (y - q) >> sh;
  }
}

/* Turn band k down by what its level says; off, if it isn't kept. */
DN_CALL void dn_band(dn_t *d, uint32_t k) {
  int32_t *z = d->z + 2u * k, re = z[0], im = z[1];
  uint32_t b = k - DN_LO, u = (uint32_t)(re < 0 ? -re : re), v = (uint32_t)(im < 0 ? -im : im);
  int32_t post, g, noise, cap = (int32_t)(DN_MOST + b * DN_TILT);
  if (b >= DN_BANDS) { z[0] = z[1] = 0; return; }
  SL_POLL(d->mic);
  if (u < v) { uint32_t t = u; u = v, v = t; }
  u = (u + ((v * 3u) >> 3)) << 7 >> (d->shift + 1);
  if (!d->frames) d->mag[b] = u, d->low[b] = d->was[b] = 32767, d->snr[b] = 256;
  d->mag[b] = d->mag[b] - (d->mag[b] >> 2) + (u >> 2);
  if (d->kept == DN_KEEP) d->was[b] = d->low[b], d->low[b] = 32767;
  g = sl_level(d->mag[b]);
  if (g < d->low[b]) d->low[b] = (int16_t)g;
  noise = (d->low[b] < d->was[b] ? d->low[b] : d->was[b]) + DN_BIAS;
  if (noise > cap) noise = cap;
  post = sl_level(u) - noise;
  if (post > DN_TOP) post = DN_TOP;
  /* power ratios, Q8: 10^(dB / 10) */
  v = post > 0 ? dn_ratio(2 * post) >> 6 : 256u;
  v = (245u * d->snr[b] + 11u * (v - 256u)) >> 8;
  g = sl_level(v) - sl_level(v + 256u);
  if (g < DN_FLOOR) g = DN_FLOOR;
  d->snr[b] = dn_ratio(2 * (post + g)) >> 6;
  g = (int32_t)dn_ratio(g + (int32_t)((k * k * 43u) >> 8));   /* and what repeating each sample takes off the top */
  z[0] = (re * g + 8192) >> 14, z[1] = (im * g + 8192) >> 14;
}

/* Bands k and 64 - k out of the packed transform, or with back back into it. */
DN_CALL void dn_split(dn_t *d, uint32_t k, uint32_t back) {
  int32_t *u = d->z + 2u * k, *w = d->z + 128u - 2u * k;
  int32_t c = d->sin[2u * k + 64u], s = d->sin[2u * k];
  int32_t er = (u[0] + w[0]) >> 1, ei = (u[1] - w[1]) >> 1, dr = u[0] - w[0], di = u[1] + w[1], tr, ti;
  if (back) c = -c;
  tr = (di * c - dr * s + 16384) >> 15, ti = (-dr * c - di * s + 16384) >> 15;
  u[0] = er + tr, u[1] = ei + ti, w[0] = er - tr, w[1] = ti - ei;
}

static int16_t dn_clip(int32_t v) { return (int16_t)(v > 32767 ? 32767 : v < -32768 ? -32768 : v); }
DN_CALL void dn_save(dn_t *d, uint32_t i) {     /* 64 values from i on */
  uint32_t end = i + 64u, sh = 12u + (uint32_t)d->shift;
  int16_t *out = d->out[((d->start >> 6) + 1u) & 1u];   /* the half that isn't playing */
  for (; i < end; i++) {
    int32_t v = ((d->z[i] >> 2) * d->sin[i] + (1 << (sh - 1u))) >> sh;
    if (!(i & 7u)) SL_POLL(d->mic);
    if (i < 64) out[i] = dn_clip(v + d->tail[i]);
    else d->tail[i - 64u] = dn_clip(v);
  }
}

static void dn_init(dn_t *d) {
  uint32_t i;
  int32_t s = 0, c = 65531;                /* c runs half a step ahead: then this goes round without drifting */
  for (i = 0; i < sizeof *d / 4; i++) ((uint32_t *)(void *)d)[i] = 0;
  for (i = 0; i < 256u; i++) {
    d->sin[i] = (int16_t)((s + 2) >> 2);
    s += (c * 25733 + (1 << 19)) >> 20, c -= (s * 25733 + (1 << 19)) >> 20;
  }
}

/* DN_K samples in and out; the two may be the same. */
DN_CALL void dn_io(dn_t *d, const int16_t *in, int16_t *out) {
  uint32_t t = d->n & 31u, i, p, at = 2u * d->n;
  if (t == 0) {                            /* a hop is complete: the last 128 samples are the next frame */
    p = d->peak > d->old ? d->peak : d->old;
    d->old = d->peak, d->peak = 0;
    d->start = at - 128u, d->job = d->n < 64u ? DN_JOBS : 0;   /* not before a whole frame is in */
    for (d->shift = -1, p >>= 1; p < 6000u && d->shift < 9; d->shift++) p <<= 1;
  }
  for (i = 0; i < 12; i++) d->in[i] = d->in[i + 4];
  for (i = 0; i < 4; i++) d->in[12 + i] = in[i];
  for (i = 0; i < 2; i++) {                /* to 8 kHz: a half-band filter */
    const int16_t *q = d->in + 3 + 2u * i;
    int32_t v = (8192 * q[5] + 5056 * (q[4] + q[6]) - 1301 * (q[2] + q[8]) + 464 * (q[0] + q[10])) >> 14;
    d->x[(at + i) & 255u] = dn_clip(v);
    if (v < 0) v = -v;
    if ((uint32_t)v > d->peak) d->peak = (uint32_t)v;
    /* Each sample twice: ssb_live_dsp.h's filter takes off what that adds above 5 kHz. */
    out[2u * i] = out[2u * i + 1u] = d->out[(d->n >> 5) & 1u][2u * t + i];
  }
  d->n++;
}

/* The next part of the frame's work. Needs DN_JOBS calls in every 32 of dn_io(), so a busy slot can go without. */
static void dn_work(dn_t *d) {
  static const uint8_t pairs[13] = {1, 6, 10, 14, 17, 19, 21, 23, 25, 27, 29, 31, 33};
  uint32_t t = d->job, i;
  if (t >= DN_JOBS) return;
  d->job++;
  if (t == 0) {
    uint32_t at = d->start;
    for (; t < 128u; t++) {
      if (!(t & 15u)) SL_POLL(d->mic);
      d->z[t] = (d->x[(at + t) & 255u] * d->sin[t]) >> (14 - d->shift);
    }
  } else if (t < 7) dn_stage(d, t - 1u, 0);
  else if (t < 19) {
    d->z[0] = d->z[1] = 0;
    for (i = pairs[t - 7u]; i < pairs[t - 6u]; i++) {
      dn_split(d, i, 0);
      dn_band(d, i);
      if (i < 32u) dn_band(d, 64u - i);
      dn_split(d, i, 1);
    }
  } else if (t < 25) dn_stage(d, t - 19u, 1);
  else {
    dn_save(d, 64u * (t - 25u));
    if (d->job == DN_JOBS) {
      d->frames++;
      if (d->kept++ == DN_KEEP) d->kept = 0;
    }
  }
}

static __attribute__((unused)) void dn_step(dn_t *d, int16_t *io) {
  dn_io(d, io, io);
  dn_work(d);
}
#endif
