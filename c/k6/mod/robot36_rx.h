/* Robot 36 Color SSTV receiver core: GP0 low-IF counts in, picture rows out. Pure C, no
   k6_api and no registers, so it also builds for a host (tests/test_k6_sstv_rx.py). The rows
   are the ones flux_sstv_kiss.h sends: 320 Y, then 160 R-Y (even rows) or B-Y (odd).

     counts (2 * ones - 64 per 64 DMA samples, ~86 kHz)
       -> mixed down by the FD6818B's 8463.54 Hz IF, 2nd-order CIC / 6 (~14.3 kHz)
       -> CORDIC phase; its step is the FM audio (the path of aprskissrx.c's receiver)
       -> mixed down by 1900 Hz, boxcars of 4 and 5 samples (the image at -3800 Hz falls in
          their nulls), CORDIC again: the phase step is the SSTV tone, 1500-2300 Hz
       -> level: 0 = 1900 Hz, +-127.5 = the ends, in 1/64
       -> a line clock kept on the 1200 Hz syncs, each pixel the mean of its 3-4 samples

   The DMA runs off no timer and its rate moves with the bus load, so the caller measures it
   (r36rx_rate) and every frequency and time here follows from that one number.
   The VIS code isn't needed, as in OpenD74's receiver: any 9 ms sync followed by a Robot 36
   separator and another sync 150 ms on starts a picture, so one joined late still shows, from
   the top. No libraries, no division but r36rx_div, no statics. SPDX-License-Identifier: MIT */
#ifndef ROBOT36_RX_H
#define ROBOT36_RX_H
#include <stdint.h>
#define R36RX_FN static __attribute__((unused))

#define R36RX_ROWS 240u
#define R36RX_STRIDE 480u
#define R36RX_SYNC 128u            /* samples of a 9 ms sync at 14.3 kHz, about */
#define R36RX_LOST 12u             /* syncs missed in a row that end a picture */

/* times in a line from the end of its sync, us in Q12 */
#define R36RX_US(us) ((int32_t)(us) << 12)
#define R36RX_LINE R36RX_US(150000)
#define R36RX_PIXEL R36RX_US(275)
#define R36RX_Y R36RX_US(3000)
#define R36RX_SEP R36RX_US(91000)
#define R36RX_C R36RX_US(97000)
#define R36RX_C_END R36RX_US(141000)
#define R36RX_LOOK R36RX_US(147500)     /* the next sync should end 2.5 ms after this */
#define R36RX_DECIDE R36RX_US(152500)

/* a sample's sync score: 1200 Hz scores 48, 1500 Hz and above -48 */
#define R36RX_FULL ((int32_t)(48 * R36RX_SYNC))
#define R36RX_MIN (R36RX_FULL / 2)      /* a new picture's sync */
#define R36RX_HOLD (R36RX_FULL / 8)     /* one at its expected place, in a picture */
#define R36RX_DROP 16              /* samples past a sync's end when it is noticed: its score is
                                      down by twice 48 for each, so 2 more in noise */

enum { R36RX_START = 1, R36RX_ROW = 2, R36RX_END = 4 }; /* events */

typedef struct {
  uint8_t row[2][R36RX_STRIDE];    /* one filling, one for the caller */
  int8_t sc[R36RX_SYNC];           /* the last 9 ms of scores */
  /* front end */
  uint32_t ph, dph;
  int32_t i1, i2, q1, q2, ci, cq, di, dq, dc;
  uint16_t ang, tang;
  /* the tone */
  uint32_t tph, dtph;
  int32_t a[4][2], b[5][2], sa[2], sb[2];
  uint32_t g;                      /* a sample's length, us in Q12 */
  int32_t kq;                      /* phase step -> level */
  /* the line */
  int32_t t, edge;                 /* time in the line; the end of the pixel being summed */
  int32_t sum, porch, sep, score, best, best_t;
  uint16_t px;
  uint8_t n, k, ka, kb, ks;
  uint8_t state;                   /* 0 looking for a sync, 1 in a first line, 2 in a picture */
  uint8_t w;                       /* the row being filled; the other is done */
  uint8_t line, done;              /* its number; the finished one's */
  uint8_t missed, gap;             /* lines without a sync: all, and in a row */
  uint8_t good;                    /* at R36RX_END: how many rows from 0 hold picture */
  int8_t parity;
  uint8_t ev;                      /* events, for the caller to clear */
} r36rx_t;

static const int8_t R36RX_SIN[64] = {
    0,    12,   25,   37,   49,   60,   71,   81,   90,   98,   106,  112,  117,
    122,  125,  126,  127,  126,  125,  122,  117,  112,  106,  98,   90,   81,
    71,   60,   49,   37,   25,   12,   0,    -12,  -25,  -37,  -49,  -60,  -71,
    -81,  -90,  -98,  -106, -112, -117, -122, -125, -126, -127, -126, -125, -122,
    -117, -112, -106, -98,  -90,  -81,  -71,  -60,  -49,  -37,  -25,  -12};
/* atan(2^-i), 2^16 a turn */
static const uint16_t R36RX_ATN[12] = {8192, 4836, 2555, 1297, 651, 326, 163, 81, 41, 20, 10, 5};
/* 2^16 / n */
static const uint16_t R36RX_REC[9] = {0, 65535, 32768, 21845, 16384, 13107, 10923, 9362, 8192};

R36RX_FN uint32_t r36rx_div(uint32_t n, uint32_t d) {
  uint32_t q = 0, bit = 1;
  while (d < n && !(d & 0x80000000u))
    d <<= 1, bit <<= 1;
  while (bit) {
    if (n >= d)
      n -= d, q |= bit;
    d >>= 1, bit >>= 1;
  }
  return q;
}

static uint16_t r36rx_phase(int32_t x, int32_t y) {
  int32_t t;
  uint32_t ang = 0;
  unsigned i;
  if (x < 0)
    x = -x, y = -y, ang = 32768;
  for (i = 0; i < 12; i++) {
    t = x;
    if (y > 0)
      x += y >> i, y -= t >> i, ang += R36RX_ATN[i];
    else
      x -= y >> i, y += t >> i, ang -= R36RX_ATN[i];
  }
  return (uint16_t)ang;
}

/* us (at most 174,000) in which the DMA made groups * 64 samples */
R36RX_FN uint32_t r36rx_period(uint32_t us, uint32_t groups) {
  return r36rx_div(us * 24576u, groups);
}
/* the sample period to use from now on: about 286,000 */
R36RX_FN void r36rx_rate(r36rx_t *r, uint32_t g) {
  uint32_t x = g * 1900u;
  r->g = g;
  /* 2^32 f g / 4.096e9; for the IF at a sixth of g */
  r->dph = g * 1410u + ((g * 151u) >> 8) + ((g * 1411u) >> 12) * 199u;
  r->dtph = x + (x >> 12) * 199u;
  r->kq = (int32_t)r36rx_div(1305600000u, g);
}
/* the struct zeroed by the caller; g as r36rx_rate */
R36RX_FN void r36rx_init(r36rx_t *r, uint32_t g) {
  r->score = -R36RX_FULL;
  {
    unsigned i;
    for (i = 0; i < R36RX_SYNC; i++)
      r->sc[i] = -48;
  }
  r->best = 0;
  r36rx_rate(r, g);
}

static void r36rx_line(r36rx_t *r, int32_t t) {
  r->t = t;
  r->edge = R36RX_Y;
  r->px = 0;
  r->sum = r->porch = r->sep = 0;
  r->n = 0;
  r->best = 0;
}
/* good: how many rows are worth keeping */
static void r36rx_finish(r36rx_t *r, unsigned good) {
  r->good = (uint8_t)good;
  r->state = 0;
  r->best = 0;
  r->ev |= R36RX_END;
}
/* the row is whole: hand it over */
static void r36rx_commit(r36rx_t *r) {
  r->done = r->line;
  r->w ^= 1;
  r->ev |= R36RX_ROW;
  if (r->line == R36RX_ROWS - 1)
    r36rx_finish(r, R36RX_ROWS);
  else
    r->line++;
}

static void r36rx_hunt(r36rx_t *r) {
  r->state = 0;
  r->best = 0;
}

/* past the place of the next sync: was it there? */
static void r36rx_sync(r36rx_t *r) {
  int32_t off = 0, t = r->t - R36RX_LINE;
  int odd = r->sep > 0, first = r->state == 1;
  int32_t sep = odd ? r->sep : -r->sep;
  /* a sync, and in the line before it a separator near 1500 or 2300 Hz: 64 samples of
     +-8160. A new picture's must be plainer */
  int hit = first ? r->best >= R36RX_MIN && sep > 64 * 5000 && sep < 64 * 11000
                  : r->best >= R36RX_HOLD && sep > 64 * 2500 && sep < 64 * 11500;
  if (hit)
    off = r->best_t - R36RX_LINE;
  if (first) {
    if (!hit) {
      r36rx_hunt(r);
      return;
    }
    r->state = 2;
    r->line = (uint8_t)odd;
    r->missed = r->gap = 0;
    r->parity = 0;
    r->ev |= R36RX_START;
    t -= off;                      /* the first line's start was only roughly known */
  } else {
    if (hit)
      r->gap = 0;
    else {
      r->missed++;
      /* one that isn't a picture after all soon misses: few are allowed early on */
      if (++r->gap >= R36RX_LOST || r->gap > r->line >> 1) {
        r36rx_finish(r, r->line + 1u - r->gap); /* to the first missing sync */
        return;
      }
    }
    t -= off >> 2;
    /* three lines more against than for: the color halves are swapped, skip one */
    if (odd == (r->line & 1)) {
      if (r->parity < 3)
        r->parity++;
    } else if (--r->parity <= -3 && r->line < R36RX_ROWS - 2) {
      r->line++;
      r->parity = 0;
    }
  }
  r36rx_commit(r);
  r36rx_line(r, t);
}

/* v: this sample's tone, 0 at 1900 Hz, +-8160 at 2300 and 1500 */
static void r36rx_tone(r36rx_t *r, int32_t v) {
  int32_t s = -v - 11220;          /* 1350 Hz */
  s >>= 6;
  if (s > 48)
    s = 48;
  if (s < -48)
    s = -48;
  r->score += s - r->sc[r->ks];
  r->sc[r->ks] = (int8_t)s;
  r->ks = (uint8_t)((r->ks + 1) & (R36RX_SYNC - 1));

  if (r->state == 0) {
    if (r->score > r->best)
      r->best = r->score;
    else if (r->best >= R36RX_MIN && r->score <= r->best - 2 * 48 * R36RX_DROP) {
      r->state = 1;
      r36rx_line(r, (int32_t)r->g * (R36RX_DROP + 2));
    } else if (r->score < 0)
      r->best = 0;
    return;
  }
  r->t += (int32_t)r->g;
  if (v > 30000)
    v = 30000;
  if (v < -30000)
    v = -30000;
  if (r->px < R36RX_STRIDE) {
    s = v > 12000 ? 12000 : v < -12000 ? -12000 : v; /* clicks count little here */
    if (r->t >= R36RX_US(1290) && r->t < R36RX_US(2200))
      r->porch += s;
    else if (r->state == 1 && r->px == 0 && r->t < R36RX_Y && r->t >= R36RX_US(2200) &&
             (r->porch > -13 * 4000 || r->porch < -13 * 11000)) {
      r36rx_hunt(r);               /* no 1500 Hz porch: not a line, a VIS bit for one */
      return;
    }
    if (r->t >= R36RX_SEP && r->t < R36RX_SEP + R36RX_US(4500))
      r->sep += s;
    /* a sample stands for the time up to it: whole into the pixel that holds its middle */
    while (r->px < R36RX_STRIDE && r->t - (int32_t)(r->g >> 1) >= r->edge) {
      if (r->edge != R36RX_Y && r->edge != R36RX_C) { /* not the edge that opens a scan */
        if (r->n) {
          int32_t p = (r->sum >> 5) * (int32_t)(R36RX_REC[r->n] >> 3);
          p = (p + (255 << 13) + (1 << 13)) >> 14;
          r->row[r->w][r->px] = (uint8_t)(p < 0 ? 0 : p > 255 ? 255 : p);
        }
        if (++r->px == 320)
          r->edge = R36RX_C - R36RX_PIXEL;
      }
      r->edge += R36RX_PIXEL;
      r->sum = 0;
      r->n = 0;
    }
    if (r->edge != R36RX_Y && r->edge != R36RX_C && r->n < 8)
      r->sum += v, r->n++;
  } else if (r->state == 2 && r->line == R36RX_ROWS - 1)
    r36rx_commit(r);               /* no sync follows the last line */
  else if (r->t >= R36RX_LOOK) {
    if (r->score > r->best)
      r->best = r->score, r->best_t = r->t;
    if (r->t >= R36RX_DECIDE)
      r36rx_sync(r);
  }
}

static void r36rx_audio(r36rx_t *r, int32_t x, int32_t y) {
  uint16_t ang = r36rx_phase(x, y);
  int32_t d = (int16_t)(uint16_t)(ang - r->ang), j;
  unsigned ix = r->tph >> 26, i;
  r->ang = ang;
  d -= r->dc >> 8;                 /* the carrier's offset */
  r->dc += d;
  r->tph += r->dtph;
  for (i = 0; i < 2; i++) {
    j = i ? -d * R36RX_SIN[ix] : d * R36RX_SIN[(ix + 16) & 63];
    r->sa[i] += j - r->a[r->ka][i];
    r->a[r->ka][i] = j;
    j = r->sa[i] >> 2;
    r->sb[i] += j - r->b[r->kb][i];
    r->b[r->kb][i] = j;
  }
  r->ka = (uint8_t)((r->ka + 1) & 3);
  if (++r->kb == 5)
    r->kb = 0;
  ang = r36rx_phase(r->sb[0], r->sb[1]);
  d = (int16_t)(uint16_t)(ang - r->tang);
  r->tang = ang;
  r36rx_tone(r, (d * r->kq) >> 10);
}

/* one count, -64 to 64 */
R36RX_FN void r36rx_count(r36rx_t *r, int32_t c) {
  uint32_t ix = r->ph >> 26;
  r->ph += r->dph;
  /* wraps by design, as unsigned: only the differences count */
  r->i1 = (int32_t)((uint32_t)r->i1 + (uint32_t)(c * R36RX_SIN[(ix + 16) & 63]));
  r->i2 = (int32_t)((uint32_t)r->i2 + (uint32_t)r->i1);
  r->q1 = (int32_t)((uint32_t)r->q1 - (uint32_t)(c * R36RX_SIN[ix]));
  r->q2 = (int32_t)((uint32_t)r->q2 + (uint32_t)r->q1);
  if (++r->k == 6) {
    int32_t a = (int32_t)((uint32_t)r->i2 - (uint32_t)r->ci);
    int32_t b = (int32_t)((uint32_t)r->q2 - (uint32_t)r->cq);
    int32_t x = (int32_t)((uint32_t)a - (uint32_t)r->di);
    int32_t y = (int32_t)((uint32_t)b - (uint32_t)r->dq);
    r->ci = r->i2, r->cq = r->q2, r->di = a, r->dq = b, r->k = 0;
    r36rx_audio(r, x, y);
  }
}
/* n counts never seen: the line clock moves on without them */
R36RX_FN void r36rx_skip(r36rx_t *r, uint32_t n) {
  if (r->state && n < 20000u)
    r->t += (int32_t)((((r->g >> 4) * n) >> 8) * 683u); /* g n / 6 */
}
#endif
