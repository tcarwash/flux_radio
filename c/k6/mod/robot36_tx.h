/* Robot 36 Color SSTV transmitter core, shared by fluxtnc.c (pictures over KISS) and
   sstvid.c (the callsign card). Standard framing, VIS 8: 240 lines of 150 ms, each
     9 ms 1200 Hz sync, 3 ms 1500 Hz porch, 320 Y samples of 275 us,
     4.5 ms separator (1500 Hz: R-Y follows, even lines; 2300 Hz: B-Y, odd lines),
     1.5 ms 1900 Hz porch, 160 chroma samples of 275 us.
   Audio is the FD6818's tone oscillator (REG_70/71), as ft8tx.c, stepped on TIM6 running
   free at 1 MHz. Every deadline is the last one plus a fixed length, so a late register
   write moves one edge and never slants the picture. TIM6 is clocked from boot; its other
   user, the host's AFSK sender, sets it up again on every call.

   The including file defines, before the include:
     R36_CTX                   its state type
     static const uint8_t *r36_row(R36_CTX *c, unsigned row);
                               row's 480 bytes (320 Y, 160 chroma), 0 for a gray line. Called
                               inside the sync pulse: must take well under 9 ms
     static void r36_poll(R36_CTX *c);
                               called all the time while waiting; keep it to a few us
     static int r36_stop(R36_CTX *c);
                               once a line; nonzero ends the transmission
   No libraries, no division, no writable statics. SPDX-License-Identifier: MIT */
#ifndef ROBOT36_TX_H
#define ROBOT36_TX_H
#include "../k6_mod.h"

#define R36_LINES 240u
#define R36_W 320u
#define R36_CW 160u
#define R36_STRIDE (R36_W + R36_CW)
#define R36_PIXEL_US 275u
#ifndef R36_GAIN
#define R36_GAIN 60u               /* REG_70 tone-1 gain, as ft8tx.c and Aura's SSTV */
#endif
#ifndef R36_LEAD_MS
#define R36_LEAD_MS 500u           /* 1900 Hz before the header: the far squelch opens */
#endif
/* lead + header + picture + margin; the core keys down by itself past this */
#define R36_TX_MS (R36_LEAD_MS + 910u + R36_LINES * 150u + 2000u)

#define R36_WORD(hz) ((uint16_t)((uint32_t)(hz) * 1032444u / 100000u)) /* constants only */
#define R36_TIM6(o) (*(volatile uint32_t *)(uintptr_t)(0x40001000u + (o)))

typedef struct {
  const k6_api_t *api;
  R36_CTX *c;
  uint16_t t;                      /* the running deadline, TIM6 us (wraps) */
  uint16_t word;                   /* REG_71 now */
} r36_t;

/* 0 -> 1500 Hz, 255 -> 2300 Hz in REG_71 words (10.32444 a Hz) */
static inline uint16_t r36_level(uint8_t v) {
  return (uint16_t)(15487u + (((uint32_t)v * 8292u) >> 8));
}
static inline void r36_tone(r36_t *r, uint16_t word) {
  if (word != r->word) {
    r->word = word;
    r->api->fd_write(0x71, word);
  }
}
/* hold what is on the air until us after the last deadline (at most 30 ms a call) */
static void r36_hold(r36_t *r, uint32_t us) {
  r->t = (uint16_t)(r->t + us);
  while ((int16_t)(uint16_t)((uint16_t)R36_TIM6(0x24) - r->t) < 0)
    r36_poll(r->c);
}
static void r36_beep(r36_t *r, uint16_t word, unsigned ms) {
  r36_tone(r, word);
  for (; ms >= 10; ms -= 10)
    r36_hold(r, 10000);
}
static void r36_scan(r36_t *r, const uint8_t *p, unsigned n) {
  for (; n; n--) {
    r36_tone(r, r36_level(p ? *p++ : 128));
    r36_hold(r, R36_PIXEL_US);
  }
}

/* One picture on the frequency the radio listens on. The caller has checked band and
   channel. 0 sent, -3 tx_on refused, -4 r36_stop, -5 the core keyed down (time up).
   Always keyed down with the tone off on return. */
static int r36_send(const k6_api_t *api, R36_CTX *c) {
  r36_t s, *r = &s;
  unsigned i, row;
  int ret = 0;
  if (api->tx_on(R36_TX_MS) != 0)
    return -3;
  r->api = api, r->c = c, r->t = 0, r->word = 0;
  R36_TIM6(0x00) = 0;              /* CR1: stop */
  R36_TIM6(0x0C) = 0;              /* DIER: no interrupt */
  R36_TIM6(0x28) = 95;             /* PSC: 96 MHz -> 1 us */
  R36_TIM6(0x2C) = 0xFFFF;         /* ARR */
  R36_TIM6(0x14) = 1;              /* EGR: load both, count from 0 */
  R36_TIM6(0x10) = 0;              /* SR */
  r36_tone(r, R36_WORD(1900));
  api->fd_write(0x70, (uint16_t)(0x8000u | (R36_GAIN << 8)));
  R36_TIM6(0x00) = 1;

  r36_beep(r, R36_WORD(1900), R36_LEAD_MS + 300);
  r36_beep(r, R36_WORD(1200), 10);
  r36_beep(r, R36_WORD(1900), 300);
  /* VIS: start, 8 (even parity in bit 7) LSB first with 1 = 1100 Hz, stop */
  r36_beep(r, R36_WORD(1200), 30);
  for (i = 0; i < 8; i++)
    r36_beep(r, ((0x88u >> i) & 1u) ? R36_WORD(1100) : R36_WORD(1300), 30);
  r36_beep(r, R36_WORD(1200), 30);

  for (row = 0; row < R36_LINES; row++) {
    const uint8_t *p;
    r36_tone(r, R36_WORD(1200));
    if (r36_stop(c)) {
      ret = -4;
      break;
    }
    if (api->tx_pa(1) < 0) {       /* no longer keyed: the core's limit */
      ret = -5;
      break;
    }
    p = r36_row(c, row);
    r36_hold(r, 9000);
    r36_tone(r, R36_WORD(1500));
    r36_hold(r, 3000);
    r36_scan(r, p, R36_W);
    r36_tone(r, (row & 1u) ? R36_WORD(2300) : R36_WORD(1500));
    r36_hold(r, 4500);
    r36_tone(r, R36_WORD(1900));
    r36_hold(r, 1500);
    r36_scan(r, p ? p + R36_W : 0, R36_CW);
  }
  api->fd_write(0x70, 0);
  api->fd_write(0x71, 0);
  R36_TIM6(0x00) = 0;
  api->tx_off();
  return ret;
}
#endif
