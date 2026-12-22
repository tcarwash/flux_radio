/* The K6 side of robot36_rx.h: the FD6818B's low IF from GP0 (selector 13) on PB1, read by
   DMA channel 1 into a ring, wide filter, AFC off, AGC on. That is aprsclk.c's set-up as
   aprskissrx.c builds it, whose frames passed their CRC on a B-chip radio; here it runs on
   the frequency already tuned, times itself with TIM6 and has twice the ring.
   Receive only. SPDX-License-Identifier: MIT */
#ifndef ROBOT36_GP0_H
#define ROBOT36_GP0_H
#include "../k6_mod.h"
#include "robot36_rx.h"

#define R36CAP_RING 2048u          /* 0.37 ms: the longest the caller may be away */
#define R36CAP_RATE_US 150000u     /* how often the DMA's rate is measured */
#define R36CAP_REG(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define R36CAP_GPIOB 0x48000400u
#define R36CAP_AHBENR R36CAP_REG(0x40021014u)
#define R36CAP_DMA(o) R36CAP_REG(0x40020000u + (o)) /* 04 IFCR 08 CCR1 0C CNDTR1 10 CPAR1 14 CMAR1 */
#define R36CAP_TIM6(o) R36CAP_REG(0x40001000u + (o))

typedef struct {
  uint8_t ring[R36CAP_RING];       /* first: word aligned */
  r36rx_t rx;
  uint32_t made, used;             /* bytes, since the start */
  uint32_t us, rate_made;          /* since the rate was last measured */
  uint32_t overruns;
  uint16_t tim, at;                /* TIM6 and the ring position at the last look */
} r36cap_t;

/* what to put back; outside r36cap_t, whose memory the caller may reuse once halted */
typedef struct {
  uint32_t ahb, hz;
  uint16_t r33, r34, r43, r73;
  uint8_t dma, rf;                 /* running; receiver set up */
} r36cap_saved_t;

static void r36cap_look(r36cap_t *c) {
  uint16_t at = (uint16_t)(R36CAP_RING - (R36CAP_DMA(0x0C) & 0xFFFFu));
  uint16_t tim = (uint16_t)R36CAP_TIM6(0x24);
  c->made += (at - c->at) & (R36CAP_RING - 1u);
  c->at = at & (R36CAP_RING - 1u);
  c->us += (uint16_t)(tim - c->tim);
  c->tim = tim;
}

/* the DMA off: r36cap_t is the caller's again. Quick; no radio register is touched */
static void r36cap_halt(r36cap_saved_t *v) {
  if (!v->dma)
    return;
  R36CAP_DMA(0x08) = 0;
  R36CAP_DMA(0x04) = 0xF;
  R36CAP_DMA(0x0C) = 0;
  R36CAP_DMA(0x10) = 0;
  R36CAP_DMA(0x14) = 0;
  R36CAP_AHBENR = v->ahb;
  R36CAP_TIM6(0x00) = 0;
  v->dma = 0;
}
/* everything as it was */
static void r36cap_stop(const k6_api_t *api, r36cap_saved_t *v) {
  r36cap_halt(v);
  if (!v->rf)
    return;
  v->rf = 0;
  api->fd_write(0x34, v->r34);
  api->fd_write(0x33, v->r33);
  api->fd_write(0x73, v->r73);
  api->tune(v->hz, v->r43 == 0x3028u);
}

/* 0, or -1 with everything as it was: PB1 or the DMA channel in use, or a register refused.
   Takes about 0.35 s. */
static int r36cap_start(const k6_api_t *api, r36cap_t *c, r36cap_saved_t *v) {
  uint32_t i;
  if ((R36CAP_REG(R36CAP_GPIOB) & (3u << 2)) != 0)
    return -1;
  v->ahb = R36CAP_AHBENR;
  R36CAP_AHBENR = v->ahb | 1u;
  if (R36CAP_DMA(0x08) & 1u) {
    R36CAP_AHBENR = v->ahb;
    return -1;
  }
  v->hz = api->rx_hz();
  v->r33 = api->fd_read(0x33), v->r34 = api->fd_read(0x34);
  v->r43 = api->fd_read(0x43), v->r73 = api->fd_read(0x73);
  v->dma = v->rf = 1;
  if (((v->r33 & 0x0100u) && api->fd_write(0x33, (uint16_t)(v->r33 & ~0x0100u)) != 0) ||
      api->fd_write(0x34, (uint16_t)((v->r34 & 0xFFF0u) | 13u)) != 0 ||
      (api->fd_read(0x34) & 15u) != 13u ||
      api->fd_write(0x73, (uint16_t)(v->r73 | 0x10u)) != 0) {
    r36cap_stop(api, v);
    return -1;
  }
  api->tune(v->hz, 1);
  api->delay_us(300000);

  for (i = 0; i < sizeof *c / 4u; i++)
    ((uint32_t *)c)[i] = 0;
  R36CAP_TIM6(0x00) = 0;
  R36CAP_TIM6(0x0C) = 0;
  R36CAP_TIM6(0x28) = 95;          /* 1 us */
  R36CAP_TIM6(0x2C) = 0xFFFF;
  R36CAP_TIM6(0x14) = 1;
  R36CAP_TIM6(0x10) = 0;
  R36CAP_TIM6(0x00) = 1;
  R36CAP_DMA(0x08) = 0;
  R36CAP_DMA(0x04) = 0xF;
  R36CAP_DMA(0x10) = R36CAP_GPIOB + 0x10u;
  R36CAP_DMA(0x14) = (uint32_t)(uintptr_t)c->ring;
  R36CAP_DMA(0x0C) = R36CAP_RING;
  R36CAP_DMA(0x08) = (3u << 12) | (1u << 7) | (1u << 5) | 1u; /* bytes, circular, always on */
  c->tim = (uint16_t)R36CAP_TIM6(0x24);
  /* its rate; a DMA that doesn't run is found by the core's clock */
  {
    uint32_t t0 = api->ms();
    while (c->us < 30000u) {
      r36cap_look(c);
      if (api->ms() - t0 > 100u)
        break;
    }
  }
  if (c->made < 65536u) {
    r36cap_stop(api, v);
    return -1;
  }
  r36rx_init(&c->rx, r36rx_period(c->us, c->made >> 6));
  c->us = 0;
  c->rate_made = c->made;
  c->used = c->made & ~63u;
  return 0;
}

static int r36cap_ones(const uint8_t *q) {
  const uint32_t *p = (const uint32_t *)(const void *)q, m = 0x02020202u;
  uint32_t a = 0, i;
  for (i = 0; i < 16; i += 4)
    a += (p[i] & m) + (p[i + 1] & m) + (p[i + 2] & m) + (p[i + 3] & m);
  a >>= 1;
  a = (a & 0x00FF00FFu) + ((a >> 8) & 0x00FF00FFu);
  return (int)((a & 0xFFFFu) + (a >> 16));
}

/* everything captured so far through the receiver; returns how many counts (each 11.7 us) */
static uint32_t r36cap_drain(r36cap_t *c) {
  uint32_t n = 0;
  r36cap_look(c);
  if (c->made - c->used > R36CAP_RING - 64u) {
    /* away too long. Whole laps are lost unseen; the next syncs correct up to 2.5 ms */
    uint32_t gone = (c->made - c->used) >> 6;
    c->overruns++;
    c->used += gone << 6;
    r36rx_skip(&c->rx, gone);
  }
  while (c->made - c->used >= 64u && n < 24u) {
    r36rx_count(&c->rx, 2 * r36cap_ones(c->ring + (c->used & (R36CAP_RING - 1u))) - 64);
    c->used += 64u;
    n++;
  }
  if (c->us >= R36CAP_RATE_US) {
    if (c->us < 174000u) {
      uint32_t g = r36rx_period(c->us, (c->made - c->rate_made) >> 6);
      r36rx_rate(&c->rx, c->rx.g + (uint32_t)((int32_t)(g - c->rx.g) >> 2));
    }
    c->us = 0;
    c->rate_made = c->made;
  }
  return n;
}
#endif
