/* Hiss suppression for live SSB, ahead of ssb_live_dsp.h: turns each 62.5 Hz band down while it holds
 * only the mic input's steady noise. 16 kHz samples, 256-point frames every 128 samples (8 ms), noise
 * found as each band's lowest level over the last 1 to 2 s, a decision-directed Wiener gain. Fixed
 * point, no divides. The work of a frame is spread over DN_STEPS calls, one a slot of 4 samples, so
 * the voice comes out 24 ms late. Include after ssb_live_dsp.h (sl_db). SPDX-License-Identifier: MIT */
#ifndef SSB_LIVE_DN_H
#define SSB_LIVE_DN_H
#include <stdint.h>

#ifndef DN_FLOOR
#define DN_FLOOR (-10 * 256)     /* most a band is turned down, Q8 dB */
#endif
#ifndef DN_MOST
#define DN_MOST (50 * 256)       /* low-band noise ceiling (188 Hz), Q8 dB, so held vowels are not taken for noise */
#endif
#ifndef DN_TILT
#define DN_TILT 28               /* Q8 dB per 62.5 Hz band (~+4.9 dB to 3 kHz) matching the comparator's blue noise */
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
#define DN_TOP (40 * 256)

typedef struct {
  int32_t re[128], im[128];
  int16_t x[256], play[128], tail[128];
  uint32_t mag[DN_BANDS];        /* smoothed magnitude, Q6 */
  uint32_t snr[DN_BANDS];        /* last frame's cleaned level over the noise, Q8 power ratio */
  int16_t low[DN_BANDS], was[DN_BANDS]; /* lowest level of this and the last DN_KEEP frames, Q8 dB */
  uint32_t n, frames, kept, peak, old;
  int32_t shift;
  void *mic;                     /* for SL_POLL */
} dn_t;

/* sin(pi / 2 * i / 128), Q14 */
static const uint16_t dn_quarter[129] = {
  0, 201, 402, 603, 804, 1005, 1205, 1406, 1606, 1806, 2006, 2205, 2404, 2603, 2801, 2999,
  3196, 3393, 3590, 3786, 3981, 4176, 4370, 4563, 4756, 4948, 5139, 5330, 5520, 5708, 5897, 6084,
  6270, 6455, 6639, 6823, 7005, 7186, 7366, 7545, 7723, 7900, 8076, 8250, 8423, 8595, 8765, 8935,
  9102, 9269, 9434, 9598, 9760, 9921, 10080, 10238, 10394, 10549, 10702, 10853, 11003, 11151, 11297, 11442,
  11585, 11727, 11866, 12004, 12140, 12274, 12406, 12537, 12665, 12792, 12916, 13039, 13160, 13279, 13395, 13510,
  13623, 13733, 13842, 13949, 14053, 14155, 14256, 14354, 14449, 14543, 14635, 14724, 14811, 14896, 14978, 15059,
  15137, 15213, 15286, 15357, 15426, 15493, 15557, 15619, 15679, 15736, 15791, 15843, 15893, 15941, 15986, 16029,
  16069, 16107, 16143, 16176, 16207, 16235, 16261, 16284, 16305, 16324, 16340, 16353, 16364, 16373, 16379, 16383,
  16384};
/* 2^(i / 32), Q14 */
static const uint16_t dn_two[33] = {
  16384, 16743, 17109, 17484, 17867, 18258, 18658, 19066, 19484, 19911, 20347, 20792, 21247, 21713, 22188, 22674,
  23170, 23678, 24196, 24726, 25268, 25821, 26386, 26964, 27554, 28158, 28774, 29405, 30048, 30706, 31379, 32066,
  32768};

static int32_t dn_sin(uint32_t i) {        /* i / 512 turn */
  uint32_t k = i & 127u;
  int32_t v = dn_quarter[i & 128u ? 128u - k : k];
  return i & 256u ? -v : v;
}
static const uint8_t dn_nibble[16] = {0, 8, 4, 12, 2, 10, 6, 14, 1, 9, 5, 13, 3, 11, 7, 15};
static uint32_t dn_rev(uint32_t i) {       /* 7 bits */
  return (uint32_t)dn_nibble[i & 15u] << 3 | dn_nibble[i >> 4] >> 1;
}
/* 20 log10(m), Q8 dB */
static int32_t dn_level(uint32_t m) {
  int32_t e = 10 * 1541;
  uint32_t k;
  if (!m) m = 1;
  while (m >= 2048u) m >>= 1, e += 1541;
  while (m < 1024u) m <<= 1, e -= 1541;
  k = (m & 1023u) >> 5;
  return e + sl_db[k] + (int32_t)(((sl_db[k + 1] - sl_db[k]) * (m & 31u)) >> 5);
}
/* 10^(v / 20), Q14, for v up to 40 dB in Q8 */
static uint32_t dn_ratio(int32_t v) {
  uint32_t e, r, k;
  v += 14 * 1541;                          /* counted from -84 dB, to stay positive */
  if (v < 0) return 0;
  e = ((uint32_t)v * 2721u) >> 22;         /* whole 6 dB steps, never one too many */
  r = (((uint32_t)v - e * 1541u) * 43536u) >> 16;
  if (r > 1023u) r = 1023u;
  k = r >> 5;
  return ((dn_two[k] + (((dn_two[k + 1] - dn_two[k]) * (r & 31u)) >> 5)) << (e > 14u ? e - 14u : 0)) >> (e < 14u ? 14u - e : 0);
}

/* Butterflies from..to of the 64 of a stage whose pairs are 1 << log apart. */
static void dn_stage(dn_t *d, uint32_t log, uint32_t from, uint32_t to, int back) {
  uint32_t b, half = 1u << log;
  for (b = from; b < to; b++) {
    uint32_t k = b & (half - 1u), i = 2u * (b - k) + k, j = i + half, a = (k << 8) >> log;
    int32_t c = dn_sin((a + 128u) & 511u), s = dn_sin(a), p, q, r = d->re[i], t = d->im[i];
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
static void dn_corner(dn_t *d, int back) {
  uint32_t i;
  for (i = 0; i < 128; i += 4) {
    int32_t *r = d->re + i, *m = d->im + i;
    int32_t a = r[0], b = r[1], c = r[2], e = r[3], f = m[0], g = m[1], h = m[2], k = m[3];
    if (!(i & 28u)) SL_POLL(d->mic);
    if (!back) {
      r[0] = (a + b + c + e + 2) >> 2, m[0] = (f + g + h + k + 2) >> 2;
      r[1] = (a - b + h - k + 2) >> 2, m[1] = (f - g - c + e + 2) >> 2;
      r[2] = (a + b - c - e + 2) >> 2, m[2] = (f + g - h - k + 2) >> 2;
      r[3] = (a - b - h + k + 2) >> 2, m[3] = (f - g + c - e + 2) >> 2;
    } else {
      r[0] = a + c + b + e, m[0] = f + h + g + k;
      r[1] = a + c - b - e, m[1] = f + h - g - k;
      r[2] = a - c - g + k, m[2] = f - h + b - e;
      r[3] = a - c + g - k, m[3] = f - h - b + e;
    }
  }
}

/* One band: its spectrum out of the packed transform, its gain, and back in. */
static void dn_band(dn_t *d, uint32_t k) {
  uint32_t b = k - DN_LO, m = 128u - k, u, v;
  int32_t c = dn_sin(2u * k + 128u), s = dn_sin(2u * k);
  int32_t ar = d->re[k] + d->re[m], ai = d->im[k] - d->im[m], br = d->im[k] + d->im[m], bi = d->re[m] - d->re[k];
  int32_t xr = (ar + ((br * c + bi * s + 8192) >> 14)) >> 1, xi = (ai + ((bi * c - br * s + 8192) >> 14)) >> 1;
  int32_t post, g, noise;
  SL_POLL(d->mic);
  u = (uint32_t)(xr < 0 ? -xr : xr), v = (uint32_t)(xi < 0 ? -xi : xi);
  if (u < v) { uint32_t t = u; u = v, v = t; }
  u = (u + ((v * 3u) >> 3)) << 7 >> (d->shift + 1);
  if (!d->frames) d->mag[b] = u, d->low[b] = d->was[b] = 32767, d->snr[b] = 256;
  d->mag[b] = d->mag[b] - (d->mag[b] >> 2) + (u >> 2);
  if (d->kept == DN_KEEP) d->was[b] = d->low[b], d->low[b] = 32767;
  g = dn_level(d->mag[b]);
  if (g < d->low[b]) d->low[b] = (int16_t)g;
  noise = (d->low[b] < d->was[b] ? d->low[b] : d->was[b]) + DN_BIAS;
  {
    int32_t cap = (int32_t)DN_MOST + (int32_t)b * DN_TILT;
    if (noise > cap) noise = cap;
  }
  post = dn_level(u) - noise;
  if (post > DN_TOP) post = DN_TOP;
  SL_POLL(d->mic);
  /* power ratios, Q8: 10^(dB / 10) */
  v = post > 0 ? dn_ratio(2 * post > DN_TOP * 2 ? DN_TOP * 2 : 2 * post) >> 6 : 256u;
  v = (245u * d->snr[b] + 11u * (v - 256u)) >> 8;
  g = dn_level(v) - dn_level(v + 256u);
  if (g < DN_FLOOR) g = DN_FLOOR;
  post = 2 * (post + g);
  d->snr[b] = post > -40 * 256 ? dn_ratio(post) >> 6 : 0;
  g = (int32_t)dn_ratio(g);
  SL_POLL(d->mic);
  xr = (xr * g + 8192) >> 14, xi = (xi * g + 8192) >> 14;
  /* Z[k] = X / 2 (1 + jW), Z[128 - k] = X* / 2 (1 + jW*), W = c + js */
  ar = (xr * (16384 - s) - xi * c + 16384) >> 15, ai = (xi * (16384 - s) + xr * c + 16384) >> 15;
  br = (xr * (16384 + s) + xi * c + 16384) >> 15, bi = (xr * c - xi * (16384 + s) + 16384) >> 15;
  d->re[k] = ar, d->im[k] = ai, d->re[m] = br, d->im[m] = bi;
}

static void dn_load(dn_t *d, uint32_t from, uint32_t to) {
  uint32_t i, at = d->n * DN_K;            /* the oldest sample */
  for (i = from; i < to; i++) {
    uint32_t r = dn_rev(i);
    int32_t a, b;
    if (!(i & 7u)) SL_POLL(d->mic);
    a = d->x[(at + 2u * i) & 255u] * dn_sin(2u * i), b = d->x[(at + 2u * i + 1u) & 255u] * dn_sin(2u * i + 1u);
    d->re[r] = a >> (14 - d->shift), d->im[r] = b >> (14 - d->shift);
  }
}

static int16_t dn_clip(int32_t v) { return (int16_t)(v > 32767 ? 32767 : v < -32768 ? -32768 : v); }
static void dn_save(dn_t *d, uint32_t from, uint32_t to) {
  uint32_t i, k;
  for (i = from; i < to; i++) {
    uint32_t r = dn_rev(i);
    if (!(i & 3u)) SL_POLL(d->mic);
    for (k = 0; k < 2; k++) {
      int32_t v = ((k ? d->im[r] : d->re[r]) >> 2) * dn_sin(2u * i + k);
      v = (v + (1 << (11 + d->shift))) >> (12 + d->shift);
      if (i < 64) d->play[2u * i + k] = dn_clip(v + d->tail[2u * i + k]);
      else d->tail[2u * i + k - 128u] = dn_clip(v);
    }
  }
}

static void dn_init(dn_t *d) {
  uint32_t i;
  for (i = 0; i < sizeof *d / 4; i++) ((uint32_t *)(void *)d)[i] = 0;
}

/* DN_K samples in and out, in place. */
static void dn_step(dn_t *d, int16_t *io) {
  uint32_t t = d->n & 31u, i, at = (d->n * DN_K) & 255u;
  for (i = 0; i < DN_K; i++) {
    int32_t v = io[i];
    d->x[at + i] = io[i];
    if (v < 0) v = -v;
    if ((uint32_t)v > d->peak) d->peak = (uint32_t)v;
    io[i] = d->play[t * DN_K + i];
  }
  d->n++;
  t = d->n & 31u;                          /* 0 once a hop is complete */
  if (t == 0) {
    uint32_t p;
    if (d->frames) dn_save(d, 60, 64), dn_save(d, 124, 128); /* their places in play and tail are free only now */
    p = d->peak > d->old ? d->peak : d->old;
    d->old = d->peak, d->peak = 0;
    for (d->shift = -1, p >>= 1; p < 6000u && d->shift < 9; d->shift++) p <<= 1;
    dn_load(d, 0, 64);
  } else if (t == 1) {
    /* one call later the ring has moved on by DN_K samples, over ones already used */
    d->n--, dn_load(d, 64, 128), d->n++;
  } else if (t == 2) dn_corner(d, 0);
  else if (t < 13) dn_stage(d, 2u + ((t - 3) >> 1), t & 1u ? 0 : 32, t & 1u ? 32 : 64, 0);
  else if (t < 18) {
    uint32_t from = DN_LO + (t - 13u) * 10u, to = from + 10u;
    if (to > DN_HI + 1u) to = DN_HI + 1u;
    for (i = from; i < to; i++) dn_band(d, i);
    if (t == 17) {
      for (i = 0; i < DN_LO; i++) d->re[i] = d->im[i] = 0;
      for (i = 129u - DN_LO; i < 128u; i++) d->re[i] = d->im[i] = 0;
      for (i = DN_HI + 1u; i < 128u - DN_HI; i++) d->re[i] = d->im[i] = 0;
      d->frames++;
      if (d->kept++ == DN_KEEP) d->kept = 0;
    }
  } else if (t < 28) dn_stage(d, 6u - ((t - 18) >> 1), t & 1u ? 32 : 0, t & 1u ? 64 : 32, 1);
  else if (t == 28) dn_corner(d, 1);
  else if (t == 29) dn_save(d, 0, 40);
  else if (t == 30) dn_save(d, 40, 60), dn_save(d, 64, 84);
  else dn_save(d, 84, 124);
}
#endif
