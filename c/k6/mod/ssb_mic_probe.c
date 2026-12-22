/* Record the RFIC's mic converter while keyed with the PA off, then print it as base64.
 * 446 MHz dummy load, needs the K6_SSB_PAON_BENCH host with its mic bit. Build defines:
 * MP_PGA (REG_18 mic gain, 0-31), MP_30 (REG_30 with the mic converter on),
 * MP_EDGE (time the stream's edges with TIM3 instead of sampling it), MP_GATE (a comparator
 * gates a timer; the value is CPU clocks a sample), MP_COMP and MP_ROUTE (find which comparator input
 * is PB1, and which output reaches which timer), MP_REG with MP_CLR and MP_SET (try one more register).
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
#if defined MP_GATE || defined MP_ROUTE || defined MP_COMP
#include "ssb_live_gate.h"
#define RINGS 0u
#define STATE gate_saved_t
#elif defined MP_EDGE
#include "ssb_live_edge.h"
#define RINGS EDGE_RINGS
#define STATE edge_t
#else
#include "ssb_live_mic.h"
#define RINGS MIC_RINGS
#define STATE mic_t
#endif
#ifndef MP_PGA
#define MP_PGA 31u
#endif
#ifndef MP_18
#define MP_18 0u             /* REG_18 bits below the gain to flip */
#endif
#ifndef MP_7D
#define MP_7D 31u
#endif
#ifndef MP_30
#define MP_30 0xc1feu
#endif
#ifndef MP_34
#define MP_34 12u            /* what GP0 carries: 12 is the mic converter's stream */
#endif
#ifndef MP_33
#define MP_33 0x0100u        /* REG_33 bits to clear: 0x0100 turns GP0's output on */
#endif
#ifndef MP_OUT
#define MP_OUT 6u            /* audio samples a slot */
#endif
#ifndef MP_STOP
#define MP_STOP 0
#endif
#define SLOT 6400u           /* 400 us at 16 MHz */

int k6_main(const k6_api_t *a) {
  static const uint8_t regs[] = {0x18, 0x7d, 0x34, 0x33, 0x50};
  uint32_t bytes = 0;
#ifndef GT
  uint32_t clocks[4];
#endif
  uint8_t *mem = a->scratch(&bytes), *raw = mem;
  STATE *m = (STATE *)(void *)(raw + RINGS);
  int16_t *pcm = (int16_t *)(void *)(m + 1);
  uint16_t saved[5];
#ifdef MP_REG
  uint16_t extra = 0, k2;            /* one more register to try: MP_CLR and MP_SET bits */
#endif
  unsigned i, n = 0, made = 0, most, k = 0;
  char line[61];
  int r = 96;
  if (bytes < RINGS + sizeof *m + 2048u) return -2;
  most = (bytes - RINGS - (unsigned)sizeof *m) / 2u;
  if (most > 3000u) most = 3000u;
#if MP_STOP == 1
  return 1;
#endif
  if (a->rx_hz() != 446000000u || a->key_down() || km_power_switch_off()) return -1;
  if (a->tx_on(1500)) return -3;
  a->tx_pa(0);
#if MP_STOP == 2
  r = 2; goto out;
#endif
  for (i = 0; i < 5; i++) saved[i] = a->fd_read(regs[i]);
  if (a->fd_write(0x30, MP_30)) { r = -4; goto out; }
  a->fd_write(0x50, saved[4] | 0x8000u);
  a->fd_write(0x18, (uint16_t)(((saved[0] & 0x07ffu) ^ MP_18) | MP_PGA << 11));
  a->fd_write(0x7d, (uint16_t)((saved[1] & ~31u) | MP_7D));
#ifdef MP_REG
  extra = a->fd_read(MP_REG), a->fd_write(MP_REG, (uint16_t)((extra & ~(MP_CLR)) | (MP_SET)));
#endif
  a->fd_write(0x34, (uint16_t)((saved[2] & ~15u) | MP_34));
  if (a->fd_write(0x33, saved[3] & ~MP_33)) { r = -5; goto put; }
  a->delay_us(600000);
#if MP_STOP == 3
  r = 3; goto put;
#endif
#if defined MP_GATE
  if (gate_start(m)) { r = -7; goto put; }
  {
    gate_t was, now;
    uint32_t skip = 1500, all = 0, left;
    int32_t sum = 0;
    a->delay_us(5000);
    was = gate_read();
    while (n < most) {
      while ((left = MP_GATE - (uint16_t)((uint16_t)GT(GT_TIME + 0x24) - was.t)) < 0x8000u && left) {}
      now = gate_read();
      if (skip) skip--;
      else {
        int32_t x = gate_sum(was, now);
        sum += x, all += (uint16_t)(now.t - was.t);
        pcm[n++] = (int16_t)(x * 4);
      }
      was = now;
    }
    k = (uint32_t)sum, made = n, n = all;
  }
  gate_stop(m);
  line[0] = (char)('0' + (m->pull >> 2 & 3)), line[1] = 0;
#elif defined MP_ROUTE
  (void)gate_start, (void)gate_stop, (void)gate_sum;
  {
    volatile uint32_t *csr = (volatile uint32_t *)0x4001001Cu;
    uint32_t a2 = GT(GT_RCC + 0x18), a1 = GT(GT_RCC + 0x1C), q, c, w, o, x, y;
    static const uint32_t tm[3] = {0x40012C00u, 0x40000400u, 0x40014000u};
    GT(GT_RCC + 0x18) = a2 | 1u | 1u << 11 | 1u << 16, GT(GT_RCC + 0x1C) = a1 | 2u;
    csr[1] = 1u, csr[2] = 64, csr[3] = 64;
    for (c = 0; c < 3; c++) for (o = 0; o < (c ? 8u : 4u); o++) {
      char *p = line; *p++ = (char)('1' + c); *p++ = (char)('0' + o); *p++ = ' ';
      if (c == 0) csr[0] = 1u | 4u << 1 | o << 9; else if (c == 1) csr[0] = (1u | 3u << 1 | o << 8) << 16; else csr[4] = 1u | 1u << 1 | o << 8;
      for (q = 0; q < 3; q++) for (w = 4; w < 8; w++) {
        uint32_t t = tm[q];
        GT(t) = 0; GT(t + 8) = 0; GT(t + 0x20) = 0; GT(t + 0x18) = 0x0101u; GT(t + 0x20) = 0; GT(t + 0x2C) = 0xFFFF; GT(t + 0x24) = 0;
        GT(t + 8) = w << 4 | (w == 4 ? 7u : 5u);
        GT(t) = 1;
        for (y = 0; y < 5000; y++) __asm volatile("");
        x = GT(t + 0x24) >> 8 & 255u; GT(t) = 0; GT(t + 8) = 0;
        *p++ = "0123456789abcdef"[x >> 4]; *p++ = "0123456789abcdef"[x & 15]; if (w == 7) *p++ = ' ';
      }
      csr[0] = 0, csr[4] = 0;
      *p = 0; a->say(line); a->delay_us(30000);
    }
    csr[1] = 0, csr[2] = 0, csr[3] = 0;
    GT(GT_RCC + 0x18) = a2; GT(GT_RCC + 0x1C) = a1; r = 97; goto put;
  }
#elif defined MP_COMP
  (void)gate_start, (void)gate_stop, (void)gate_sum;
  {
    volatile uint32_t *csr = (volatile uint32_t *)0x4001001Cu;
    uint32_t en = GT(GT_RCC + 0x18), md = GT(0x48000400u), v, u, q, j, c, z, w;
    GT(GT_RCC + 0x18) = en | 1u;
    for (z = 0; z < 2; z++) {
      GT(0x48000400u) = z ? md | 0xCu : md & ~0xCu;
      csr[1] = 1u | MP_COMP << 1; csr[2] = 64; csr[3] = 64;
      for (c = 0; c < 3; c++) for (u = 0; u < 4; u++) {
        char *p = line; *p++ = (char)('1' + c); *p++ = z ? 'a' : 'i'; *p++ = (char)('0' + u); *p++ = ' ';
        for (v = 0; v < (c == 2 ? 4u : 8u); v++) {
          volatile uint32_t *r2 = c == 2 ? csr + 4 : csr;
          uint32_t bit = c == 1 ? 1u << 30 : 1u << 14;
          *r2 = c == 1 ? (1u | v << 1 | u << 4) << 16 : 1u | v << 1 | u << 4;
          a->delay_us(300);
          for (q = 0, j = 0; j < 255; j++) q += (*r2 & bit) != 0;
          w = *r2; (void)w;
          *p++ = "0123456789abcdef"[q >> 4]; *p++ = "0123456789abcdef"[q & 15]; *p++ = ' ';
          *r2 = 0;
        }
        *p = 0; a->say(line); a->delay_us(30000);
      }
    }
    csr[1] = 0, csr[2] = 0, csr[3] = 0;
    GT(0x48000400u) = md; GT(GT_RCC + 0x18) = en; r = 97; goto put;
  }
#elif defined MP_EDGE
  i = (unsigned)edge_start(m, (uint32_t *)(void *)raw, clocks);
  if (i) { r = i == ~0u ? -6 : -7; goto put; }
  uint32_t seen = 0, quiet = 0;
  while (n < most) {
    edge_pump(m, (const uint32_t *)(const void *)raw, 4);
    for (; made < m->made; made++)
      if (made >= 600u && n < most) pcm[n++] = m->out[made % EDGE_OUT];
    if (m->lag > EDGE_N - 32u) { r = -8; break; }
    if (m->got != seen) seen = m->got, quiet = 0;
    else if (++quiet > 2000u) { r = -9; break; }   /* the edges stopped */
  }
  k = m->lag << 16, made = n, n = (unsigned)m->got;
  if (r != 96) {
    char *q = line;
    uint32_t v[4] = {EDGE_R32(TIM3_AT + 0x10), EDGE_R32(EDGE_DMA3 + 4), m->lag, m->got};
    for (i = 0; i < 32; i++) *q++ = "0123456789abcdef"[v[i >> 3] >> (28 - 4 * (i & 7)) & 15];
    *q = 0;
  }
  edge_stop(clocks);
#else
  if (mic_start(m, raw, clocks)) { r = -6; goto put; }
  {
#if MP_STOP == 4
    mic_stop(clocks); r = 4; goto put;
#endif
    uint16_t due = (uint16_t)(MIC_TIM() + SLOT);
    unsigned slot = 0;

    while (n + MP_OUT <= most) {
      uint32_t end;
      uint16_t late;
      while ((int16_t)(MIC_TIM() - due) < 0) {
        mic_pump(m, raw, 1);
        
      }
      end = mic_total(m, MIC_RAW - MIC_CNDTR());
      late = (uint16_t)(MIC_TIM() - due);
      end -= (late * 5700u) >> 14;              /* about 5.7 samples a microsecond */
      while (m->got < end) mic_pump(m, raw, 1);
      if (slot++ < 2) m->at = end, m->gi = end / MIC_GROUP, m->cum = 0;
      else {
        mic_slot(m, end, pcm + n, MP_OUT, 65536u / MP_OUT);
        if (slot > 100) n += MP_OUT;            /* let the offset filter settle */
      }
      due = (uint16_t)(due + SLOT);
    }
    k = m->worst | m->lag << 16, made = n;
    n = (unsigned)(m->at >> 6);
  }
  mic_stop(clocks);
#endif
put:
#ifdef MP_REG
  k2 = a->fd_read(MP_REG), a->fd_write(MP_REG, extra);
  for (i = 0; i < 8; i++) line[1 + i] = "0123456789abcdef"[((uint32_t)extra << 16 | k2) >> (28 - 4 * i) & 15];
  line[9] = 0;
#endif
  for (i = 5; i > 0; i--) a->fd_write(regs[i - 1], saved[i - 1]);
  a->fd_write(0x30, 0xc1fau);
out:
  a->tx_off();
#ifdef MP_EDGE
  if (r == -8 || r == -9) a->say(line);
#endif
#ifdef MP_GATE
  a->say(line);
#endif
  if (r == 96) {
    static const char b64[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    const uint8_t *p = (const uint8_t *)(const void *)pcm;
    unsigned len = made * 2u, j;
    uint32_t v[3];
    v[0] = k, v[1] = n, v[2] = (uint32_t)saved[0] << 16 | saved[1];
    for (j = 0, i = 0; j < 3; j++)
      for (k = 0; k < 8; k++) line[i++] = "0123456789abcdef"[v[j] >> (28 - 4 * k) & 15];
    line[i] = 0;
    a->say(line);
    for (i = 0; i < len; i += 45) {
      for (j = 0, k = 0; j < 45 && i + j < len; j += 3) {
        uint32_t w = (uint32_t)p[i + j] << 16 | (i + j + 1 < len ? (uint32_t)p[i + j + 1] << 8 : 0) | (i + j + 2 < len ? p[i + j + 2] : 0);
        line[k++] = b64[w >> 18], line[k++] = b64[w >> 12 & 63], line[k++] = b64[w >> 6 & 63], line[k++] = b64[w & 63];
      }
      line[k] = 0;
      a->say(line);
    }
  }
  return r;
}
