/* Hiss suppression for live SSB, ahead of ssb_live_dsp.h: turns each 62.5 Hz band down while it holds
 * only the mic input's steady noise. Works at 8 kHz inside, on 128-point frames every 64 samples (8 ms), noise
 * found as each band's lowest level over the last 1 to 2 s, a decision-directed Wiener gain. Fixed
 * point, no divides. The work of a frame is spread over DN_JOBS calls, one a slot of 4 samples, so
 * the voice comes out 24 ms late. Include after ssb_live_dsp.h (sl_db). SPDX-License-Identifier: MIT */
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
#define DN_JOBS 24u
#define DN_TOP (40 * 256)

typedef struct {
  int32_t re[64], im[64];
  int16_t in[16];                /* 16 kHz, newest last */
  int16_t x[256], out[2][64], tail[64];
  uint32_t mag[DN_BANDS];        /* smoothed magnitude, Q6 */
  uint32_t snr[DN_BANDS];        /* last frame's cleaned level over the noise, Q8 power ratio */
  int16_t low[DN_BANDS], was[DN_BANDS]; /* lowest level of this and the last DN_KEEP frames, Q8 dB */
  uint32_t n, start, job, frames, kept, peak, old;
  int32_t shift;
  void *mic;                     /* for SL_POLL */
} dn_t;

/* sin(pi / 2 * i / 64), Q14 */
static const uint16_t dn_quarter[65] = {
  0, 402, 804, 1205, 1606, 2006, 2404, 2801, 3196, 3590, 3981, 4370, 4756, 5139, 5520, 5897,
  6270, 6639, 7005, 7366, 7723, 8076, 8423, 8765, 9102, 9434, 9760, 10080, 10394, 10702, 11003, 11297,
  11585, 11866, 12140, 12406, 12665, 12916, 13160, 13395, 13623, 13842, 14053, 14256, 14449, 14635, 14811, 14978,
  15137, 15286, 15426, 15557, 15679, 15791, 15893, 15986, 16069, 16143, 16207, 16261, 16305, 16340, 16364, 16379,
  16384};
/* 2^(i / 32), Q14 */
static const uint16_t dn_two[33] = {
  16384, 16743, 17109, 17484, 17867, 18258, 18658, 19066, 19484, 19911, 20347, 20792, 21247, 21713, 22188, 22674,
  23170, 23678, 24196, 24726, 25268, 25821, 26386, 26964, 27554, 28158, 28774, 29405, 30048, 30706, 31379, 32066,
  32768};

DN_CALL int32_t dn_sin(uint32_t i) {       /* i / 256 turn */
  uint32_t k = i & 63u;
  int32_t v = dn_quarter[i & 64u ? 64u - k : k];
  return i & 128u ? -v : v;
}
static const uint8_t dn_nibble[16] = {0, 8, 4, 12, 2, 10, 6, 14, 1, 9, 5, 13, 3, 11, 7, 15};
static uint32_t dn_rev(uint32_t i) {       /* 6 bits */
  return (uint32_t)dn_nibble[i & 15u] << 2 | dn_nibble[i >> 4] >> 2;
}
/* 20 log10(m), Q8 dB */
DN_CALL int32_t dn_level(uint32_t m) {
  int32_t e = 10 * 1541;
  uint32_t k;
  if (!m) m = 1;
  while (m >= 2048u) m >>= 1, e += 1541;
  while (m < 1024u) m <<= 1, e -= 1541;
  k = (m & 1023u) >> 5;
  return e + sl_db[k] + (int32_t)(((sl_db[k + 1] - sl_db[k]) * (m & 31u)) >> 5);
}
/* 10^(v / 20), Q14, for v up to 40 dB in Q8 */
DN_CALL uint32_t dn_ratio(int32_t v) {
  uint32_t e, r, k;
  v += 14 * 1541;                          /* counted from -84 dB, to stay positive */
  if (v < 0) return 0;
  e = ((uint32_t)v * 2721u) >> 22;         /* whole 6 dB steps, never one too many */
  r = (((uint32_t)v - e * 1541u) * 43536u) >> 16;
  if (r > 1023u) r = 1023u;
  k = r >> 5;
  return ((dn_two[k] + (((dn_two[k + 1] - dn_two[k]) * (r & 31u)) >> 5)) << (e > 14u ? e - 14u : 0)) >> (e < 14u ? 14u - e : 0);
}

/* The 32 butterflies of a stage whose pairs are 1 << log apart. */
DN_CALL void dn_stage(dn_t *d, uint32_t log, int back) {
  uint32_t b, half = 1u << log;
  for (b = 0; b < 32; b++) {
    uint32_t k = b & (half - 1u), i = 2u * (b - k) + k, j = i + half, a = (k << 7) >> log;
    int32_t c = dn_sin(a + 64u), s = dn_sin(a), p, q, r = d->re[i], t = d->im[i];
    if (!(b & 7u)) SL_POLL(d->mic);
    if (!back) {                           /* time in bit-reversed order; halved each stage */
      p = (d->re[j] * c + d->im[j] * s + 8192) >> 14, q = (d->im[j] * c - d->re[j] * s + 8192) >> 14;
      d->re[i] = (r + p + 1) >> 1, d->im[i] = (t + q + 1) >> 1;
      d->re[j] = (r - p + 1) >> 1, d->im[j] = (t - q + 1) >> 1;
    } else {                               /* back to bit-reversed order */
      p = r - d->re[j], q = t - d->im[j];
      d->re[i] = r + d->re[j], d->im[i] = t + d->im[j];
      d->re[j] = (p * c - q * s + 8192) >> 14, d->im[j] = (q * c + p * s + 8192) >> 14;
    }
  }
}

/* The two stages without real twiddles: the first two there, the last two back. */
DN_CALL void dn_corner(dn_t *d, uint32_t back) {
  static const uint8_t to[2][3] = {{1, 2, 3}, {3, 1, 2}};
  const uint8_t *o = to[back];
  uint32_t i, x = 1u + back, y = 2u - back;
  int32_t half = back ? 0 : 2;
  for (i = 0; i < 64; i += 4) {
    int32_t *r = d->re + i, *m = d->im + i;
    int32_t a = r[0] + half, b = r[x], c = r[y], e = r[3], f = m[0] + half, g = m[x], h = m[y], k = m[3], t;
    if (!(i & 28u)) SL_POLL(d->mic);
    t = a + b, a -= b, b = c + e, c -= e;
    r[0] = (t + b) >> half, r[o[1]] = (t - b) >> half;
    t = f + g, f -= g, g = h + k, h -= k;
    m[0] = (t + g) >> half, m[o[1]] = (t - g) >> half;
    r[o[0]] = (a + h) >> half, r[o[2]] = (a - h) >> half;
    m[o[0]] = (f - c) >> half, m[o[2]] = (f + c) >> half;
  }
}

/* A band's gain, Q14, from its spectrum; 0 for one that isn't kept. */
DN_CALL int32_t dn_gain(dn_t *d, uint32_t k, int32_t re, int32_t im) {
  uint32_t b = k - DN_LO, u = (uint32_t)(re < 0 ? -re : re), v = (uint32_t)(im < 0 ? -im : im);
  int32_t post, g, noise, cap = (int32_t)(DN_MOST + b * DN_TILT);
  if (b >= DN_BANDS) return 0;
  SL_POLL(d->mic);
  if (u < v) { uint32_t t = u; u = v, v = t; }
  u = (u + ((v * 3u) >> 3)) << 7 >> (d->shift + 1);
  if (!d->frames) d->mag[b] = u, d->low[b] = d->was[b] = 32767, d->snr[b] = 256;
  d->mag[b] = d->mag[b] - (d->mag[b] >> 2) + (u >> 2);
  if (d->kept == DN_KEEP) d->was[b] = d->low[b], d->low[b] = 32767;
  g = dn_level(d->mag[b]);
  if (g < d->low[b]) d->low[b] = (int16_t)g;
  noise = (d->low[b] < d->was[b] ? d->low[b] : d->was[b]) + DN_BIAS;
  if (noise > cap) noise = cap;
  post = dn_level(u) - noise;
  if (post > DN_TOP) post = DN_TOP;
  /* power ratios, Q8: 10^(dB / 10) */
  v = post > 0 ? dn_ratio(2 * post) >> 6 : 256u;
  v = (245u * d->snr[b] + 11u * (v - 256u)) >> 8;
  g = dn_level(v) - dn_level(v + 256u);
  if (g < DN_FLOOR) g = DN_FLOOR;
  d->snr[b] = dn_ratio(2 * (post + g)) >> 6;
  return (int32_t)dn_ratio(g + (int32_t)((k * k * 43u) >> 8));   /* and what repeating each sample takes off the top */
}

/* Bands k and 64 - k: out of the packed transform, their gains, and back in. */
DN_CALL void dn_pair(dn_t *d, uint32_t k) {
  uint32_t m = 64u - k;
  int32_t c = dn_sin(2u * k + 64u), s = dn_sin(2u * k), g, h;
  int32_t er = (d->re[k] + d->re[m]) >> 1, ei = (d->im[k] - d->im[m]) >> 1;
  int32_t dr = d->re[k] - d->re[m], di = d->im[k] + d->im[m];
  /* times -j W*, W = c + js */
  int32_t tr = (di * c - dr * s + 16384) >> 15, ti = (-dr * c - di * s + 16384) >> 15;
  int32_t ar = er + tr, ai = ei + ti, br = er - tr, bi = ei - ti;     /* band k, band 64 - k conjugated */
  g = dn_gain(d, k, ar, ai), h = k == m ? g : dn_gain(d, m, br, bi);
  SL_POLL(d->mic);
  ar = (ar * g + 8192) >> 14, ai = (ai * g + 8192) >> 14, br = (br * h + 8192) >> 14, bi = (bi * h + 8192) >> 14;
  er = (ar + br) >> 1, ei = (ai + bi) >> 1, dr = ar - br, di = ai - bi;
  /* times jW */
  tr = (-di * c - dr * s + 16384) >> 15, ti = (dr * c - di * s + 16384) >> 15;
  d->re[k] = er + tr, d->im[k] = ei + ti, d->re[m] = er - tr, d->im[m] = ti - ei;
}

DN_CALL void dn_load(dn_t *d, uint32_t from) {
  uint32_t i, at = d->start;
  for (i = from; i < from + 32u; i++) {
    uint32_t r = dn_rev(i);
    if (!(i & 7u)) SL_POLL(d->mic);
    d->re[r] = (d->x[(at + 2u * i) & 255u] * dn_sin(2u * i)) >> (14 - d->shift);
    d->im[r] = (d->x[(at + 2u * i + 1u) & 255u] * dn_sin(2u * i + 1u)) >> (14 - d->shift);
  }
}

static int16_t dn_clip(int32_t v) { return (int16_t)(v > 32767 ? 32767 : v < -32768 ? -32768 : v); }
DN_CALL void dn_save(dn_t *d, uint32_t from) {
  uint32_t i, k;
  int16_t *out = d->out[((d->start >> 6) + 1u) & 1u];   /* the half that isn't playing */
  for (i = from; i < from + 32u; i++) {
    uint32_t r = dn_rev(i);
    if (!(i & 3u)) SL_POLL(d->mic);
    for (k = 0; k < 2; k++) {
      int32_t v = ((k ? d->im[r] : d->re[r]) >> 2) * dn_sin(2u * i + k);
      v = (v + (1 << (11 + d->shift))) >> (12 + d->shift);
      if (i < 32) out[2u * i + k] = dn_clip(v + d->tail[2u * i + k]);
      else d->tail[2u * i + k - 64u] = dn_clip(v);
    }
  }
}

static void dn_init(dn_t *d) {
  uint32_t i;
  for (i = 0; i < sizeof *d / 4; i++) ((uint32_t *)(void *)d)[i] = 0;
}

/* DN_K samples in and out, in place. */
static void dn_io(dn_t *d, int16_t *io) {
  uint32_t t = d->n & 31u, i, p, at = 2u * d->n;
  if (t == 0) {                            /* a hop is complete: the last 128 samples are the next frame */
    p = d->peak > d->old ? d->peak : d->old;
    d->old = d->peak, d->peak = 0;
    d->start = at - 128u, d->job = d->n < 64u ? DN_JOBS : 0;   /* not before a whole frame is in */
    for (d->shift = -1, p >>= 1; p < 6000u && d->shift < 9; d->shift++) p <<= 1;
  }
  for (i = 0; i < 12; i++) d->in[i] = d->in[i + 4];
  for (i = 0; i < 4; i++) d->in[12 + i] = io[i];
  for (i = 0; i < 2; i++) {                /* to 8 kHz: a half-band filter */
    const int16_t *q = d->in + 3 + 2u * i;
    int32_t v = (8192 * q[5] + 5056 * (q[4] + q[6]) - 1301 * (q[2] + q[8]) + 464 * (q[0] + q[10])) >> 14;
    d->x[(at + i) & 255u] = dn_clip(v);
    if (v < 0) v = -v;
    if ((uint32_t)v > d->peak) d->peak = (uint32_t)v;
    /* Each sample twice: ssb_live_dsp.h's filter takes off what that adds above 5 kHz. */
    io[2u * i] = io[2u * i + 1u] = d->out[(d->n >> 5) & 1u][2u * t + i];
  }
  d->n++;
}

/* The next part of the frame's work. Needs DN_JOBS calls in every 32 of dn_io(), so a busy slot can go without. */
static void dn_work(dn_t *d) {
  static const uint8_t pairs[11] = {1, 8, 13, 16, 18, 20, 23, 25, 28, 30, 33};
  uint32_t t = d->job, i;
  if (t >= DN_JOBS) return;
  d->job++;
  if (t < 2) dn_load(d, 32u * t);
  else if (t == 2) dn_corner(d, 0);
  else if (t < 7) dn_stage(d, t - 1u, 0);
  else if (t < 17) {
    d->re[0] = d->im[0] = 0;
    for (i = pairs[t - 7u]; i < pairs[t - 6u]; i++) dn_pair(d, i);
  } else if (t < 21) dn_stage(d, 22u - t, 1);
  else if (t == 21) dn_corner(d, 1);
  else {
    dn_save(d, 32u * (t - 22u));
    if (t == 23) {
      d->frames++;
      if (d->kept++ == DN_KEEP) d->kept = 0;
    }
  }
}

static __attribute__((unused)) void dn_step(dn_t *d, int16_t *io) {
  dn_io(d, io);
  dn_work(d);
}
#endif
