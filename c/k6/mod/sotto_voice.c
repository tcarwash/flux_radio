/* Sotto digital voice transmit with the radio's own mic, 1200 bit/s voice in 4800 baud FSK packets, for the
 * everyday firmware. PTT in SOTTO mode runs it for one over, on the VFO's transmit frequency and power, as
 * ssb_usb.c does for USB: talk at the green light. Transmit only. Its tables are three data objects in the
 * module library (sotto_voice_io.h).
 *
 * It needs no firmware service of its own, only the calls live SSB uses (K6_SSB_TX=1). It does need more RAM
 * than a module is given, and takes it from the main stack: see spare().
 *
 * SV_BENCH_MS: no PTT, one over of that length started from the cable. Dummy load only.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 7
#define K6_MODULE_OPT z
#include "../k6_mod.h"
#include "sotto_m0rt.h"
#include "sotto_voice_io.h"
#include "sotto_slim_context.inc"
#include "../../fixed/fx_tables.c"
#include "sotto_live_engine.h"
K6_MODULE_NAME("SOTTO");

#ifndef SV_GAIN
#define SV_GAIN 256              /* of the mic, in 1/256: right for the built-in one and the bench cable */
#endif
#define SV_LEASE_MS 119000u      /* the radio cuts a module off at 120 s, and at its own time-out */
#ifdef SV_BENCH_MS
#define SV_TALK_MS SV_BENCH_MS
#define RELEASED() 0
#else
#define SV_TALK_MS 116000u       /* what is left sends the last packets */
#define RELEASED() (R32(0x48000010u) >> 10 & 1u)   /* PA10, low while PTT is held */
#endif

#define R32(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define RCC 0x40021000u
#define TIM3 0x40000400u
#define TIM17 0x40014800u
#define COMP 0x4001001Cu
#define GPIOB 0x48000400u
#define NVIC 0xE000E100u
#define VEC(irq) R32(0x20000040u + 4u * (irq))     /* the vector table while keyed (hal/txdog.rs) */
#define MIC_IRQ 22u                                /* TIM17 */
#define MIC_AT R32(0x200000BCu)                    /* a vector no interrupt has: where the reader's state is */
#define PERIOD 12000                               /* 96 MHz / 8 kHz */

/* ---- the mic: REG_34 code 12 puts its converter's 1-bit stream on PB1, a comparator lets TIM3 count the
 * clocks it is high, and TIM17's interrupt takes a sample 8000 times a second (ssb_live_gate.h). ---- */
typedef struct {
  sl_pcm_t *ring;
  int32_t dc;
  uint16_t t, a;
  uint32_t warm;
  uint32_t was[4], vec, spare, prio;
} mic_t;

static void mic_irq(void) {
  mic_t *m = (mic_t *)(uintptr_t)MIC_AT;
  uint32_t mask;
  uint16_t t, a;
  int32_t dt, s, e;
  R32(TIM17 + 0x10) = 0;
  __asm volatile("mrs %0, primask\n cpsid i" : "=l"(mask));
  t = (uint16_t)R32(TIM17 + 0x24), a = (uint16_t)R32(TIM3 + 0x24);
  __asm volatile("msr primask, %0" ::"l"(mask) : "memory");
  /* the stream's sum over the real time since the last reading, scaled to PERIOD: a late interrupt moves a
   * sample but adds no step from the comparator's offset */
  dt = PERIOD + t - m->t;
  s = (2 * (int32_t)(uint16_t)(a - m->a) - dt) * 4;
  m->t = t, m->a = a;
  e = PERIOD - dt;
  if (e > 2000) e = 2000;
  if (e < -2000) e = -2000;
  s += (s * ((e * 1398) >> 8)) >> 16;
  if (m->warm) {
    m->warm--, m->dc = s * 256;
    return;
  }
  m->dc += (s * 256 - m->dc) >> 8;
  s = ((s - (m->dc >> 8)) * SV_GAIN) >> 8;
  (void)sl_pcm_sample(m->ring, (int16_t)(s > 32767 ? 32767 : s < -32768 ? -32768 : s));
}

static int mic_start(mic_t *m, sl_pcm_t *ring) {
  uint32_t apb1 = R32(RCC + 0x1C), apb2 = R32(RCC + 0x18);
  if ((apb1 & 2u) || (apb2 & 1u << 18)) return -1;   /* a timer is in use */
  m->ring = ring, m->warm = 8, m->t = 0, m->a = 0;
  m->was[0] = apb1, m->was[1] = apb2, m->was[2] = R32(GPIOB), m->was[3] = R32(GPIOB + 0x0C);
  m->vec = VEC(MIC_IRQ), m->spare = MIC_AT, m->prio = R32(NVIC + 0x314);
  VEC(MIC_IRQ) = (uint32_t)(uintptr_t)mic_irq | 1u, MIC_AT = (uint32_t)(uintptr_t)m;
  R32(RCC + 0x18) = apb2 | 1u << 18 | 1u, R32(RCC + 0x1C) = apb1 | 2u;
  R32(COMP + 4) = 1, R32(COMP + 8) = 112;            /* the DAC level SSB found cleanest */
  R32(GPIOB + 0x0C) = m->was[3] & ~0xCu, R32(GPIOB) = m->was[2] | 0xCu;   /* PB1 analog, no pull */
  R32(COMP) = 1u | 4u << 1 | 3u << 9;
  R32(TIM3 + 0x2C) = 0xFFFF, R32(TIM3 + 0x18) = 1, R32(TIM3 + 8) = 5u << 4 | 5u, R32(TIM3) = 1;
  R32(TIM17 + 0x28) = 0, R32(TIM17 + 0x2C) = PERIOD - 1, R32(TIM17 + 0x14) = 1;
  R32(TIM17 + 0x10) = 0, R32(TIM17 + 0x0C) = 1;
  R32(NVIC + 0x314) = (m->prio & ~0xFF0000u) | 0x800000u;
  R32(NVIC + 0x180) = 1u << MIC_IRQ, R32(NVIC) = 1u << MIC_IRQ, R32(TIM17) = 1;
  return 0;
}

static void mic_stop(mic_t *m) {
  if (!m->ring) return;
  m->ring = 0;
  R32(NVIC + 0x80) = 1u << MIC_IRQ;
  __asm volatile("dsb\n isb");
  R32(RCC + 0x0C) |= 1u << 18, R32(RCC + 0x0C) &= ~(1u << 18);
  R32(RCC + 0x10) |= 2u, R32(RCC + 0x10) &= ~2u;
  R32(NVIC + 0x180) = 1u << MIC_IRQ, R32(NVIC + 0x314) = m->prio;
  R32(COMP) = 0, R32(COMP + 4) = 0, R32(COMP + 8) = 0;
  R32(GPIOB) = (R32(GPIOB) & ~0xCu) | (m->was[2] & 0xCu), R32(GPIOB + 0x0C) = m->was[3];
  R32(RCC + 0x18) = m->was[1], R32(RCC + 0x1C) = m->was[0];
  VEC(MIC_IRQ) = m->vec, MIC_AT = m->spare;
}

/* A module has a stack of its own, which interrupts and the calls it makes use too, so the main stack is idle
 * from where the firmware left it down to its floor. The firmware paints just that part before it starts a
 * module, except the top SP_SKIP bytes, and reads the paint afterwards to see how deep the stack went
 * (paint_free_ram and free_ram in pager.rs). So the longest painted run is the memory to borrow, and it has to
 * be painted again before returning, or the firmware takes it for a stack that ran out and restarts. */
#define PAINT 0xA5A5A5A5u
#define SP_SKIP 128u
#define RAM_END 0x20005FF0u
static uint32_t spare(uint32_t *bytes) {
  uint32_t p, n = 0, at = 0;
  *bytes = 0;
  for (p = 0x20004000u; p < RAM_END; p += 4) {
    n = R32(p) == PAINT ? n + 4 : 0;
    if (n > *bytes) *bytes = n, at = p + 4 - n;
  }
  return at;
}

/* ---- one over ---- */
typedef struct {
  const k6_api_t *a;
  slim_enc_t *enc;
  sotto_io_t io;
  mic_t mic;
  uint32_t since;
  uint8_t sending;                 /* 1: the packet is in the chip and settles, 2: on the air */
} live_t;

static const uint8_t regs[] = {0x3f, 0x59, 0x58, 0x70, 0x72, 0x5a, 0x5b, 0x5c, 0x5d, 0x18, 0x7d, 0x34, 0x33};
#define FSK_REGS 9u
#define REGS 13u
static const uint16_t vals[FSK_REGS] = {0x8000, 0x00f8, 0x00e1, 0x0095, 0xc194, 0x076b, 0x3e36, 0x5625, 0x4100};

static int keyed(const k6_api_t *a) { return (a->fd_read(0x30) & 2u) != 0; }

static int encode(void *v, const int16_t *p, uint8_t *f) {
  live_t *c = v;
  int r = slim_encode10(c->enc, p, f);
  return c->io.fault ? -1 : r;
}
static int flush(void *v, uint8_t *f) {
  live_t *c = v;
  int r = slim_flush(c->enc, f);
  return c->io.fault ? -1 : r;
}
/* a 33-word packet into the chip's FIFO; it goes out 20 ms later, with the PA on throughout */
static int start(void *v, const uint16_t *p) {
  live_t *c = v;
  const k6_api_t *a = c->a;
  unsigned i;
  int bad = a->fd_write(0x59, 0x00f8) | a->fd_write(0x02, 0);
  for (i = 0; i < FSK_REGS; i++)   /* the 0x4819 swings 0.863 times as far for the same deviation code */
    bad |= a->fd_write(regs[i], (uint16_t)(vals[i] + (i == 3 && a->fd_read(0) == 0x4819 ? 3 : 0)));
  bad |= a->fd_write(0x59, 0x80f8) | a->fd_write(0x59, 0x00f8);
  for (i = 0; i < 33; i++) bad |= a->fd_write(0x5f, p[i]);
  c->since = a->ms(), c->sending = 1;
  return bad || !keyed(a) ? -1 : 0;
}
static int poll(void *v) {
  live_t *c = v;
  const k6_api_t *a = c->a;
  uint32_t t = a->ms() - c->since;
  if (c->sending == 1) {
    if (t < 20) return 0;
    c->sending = 2;
    return a->fd_write(0x59, 0x08f8);
  }
  if (!keyed(a) || t > 700) return -1;
  if (!(a->fd_read(0x0c) & 1u)) return 0;
  return a->fd_write(0x59, 0x00f8) ? -1 : 1;
}
static void stop(void *v) { mic_stop(&((live_t *)v)->mic); }
static void end(void *v) { (void)v; }

/* One stray reading of the line (RF near the radio) is not a release. */
static int let_go(const k6_api_t *a) {
  unsigned n = 0;
  while (RELEASED())
    if (n++ == 4) return 1;
    else a->delay_us(500);
  return km_power_switch_off();
}

static int talk(const k6_api_t *a, live_t *c, sl_engine_t *s) {
  sl_ops_t o;
  uint32_t t0 = a->ms();
  int r;
  o.encode = encode, o.flush = flush, o.start = start, o.poll = poll, o.stop_capture = stop, o.abort = end, o.end = end;
  if (mic_start(&c->mic, &s->mic)) return -6;
  a->led(1);
  for (;;) {
    if (s->phase == SL_CAPTURE && (a->ms() - t0 >= SV_TALK_MS || let_go(a))) {
      a->led(0);
      if (sl_engine_release(s, &o, c)) return -7;
    }
    r = sl_engine_tick(s, &o, c);
    if (r) return r < 0 ? -9 : (int)s->tx.encoded;
    if (a->ms() - t0 > SV_LEASE_MS) return -10;
    if (s->mic.produced == s->mic.consumed && !s->pending) a->delay_us(300);
  }
}

static int over(const k6_api_t *a, live_t *c, sl_engine_t *s) {
  uint16_t was[REGS];
  unsigned i, n;
  int r;
  if (sl_engine_begin(s, a->ticks() | 1u, a->ms())) return -11;
  if (a->tx_on(0x80000000u | SV_LEASE_MS)) return -3;        /* bit 31: key with the PA off, at the VFO's power */
  for (i = 0; i < REGS; i++) was[i] = a->fd_read(regs[i]);
  /* The mic converter on, both gain stages full, its bits on GP0. */
  r = a->fd_write(0x30, 0xc1fe) | a->fd_write(0x18, was[9] | 0xf807u) | a->fd_write(0x7d, was[10] | 0x1fu) |
      a->fd_write(0x34, (uint16_t)((was[11] & ~15u) | 12u)) | a->fd_write(0x33, was[12] & ~0x0100u) | a->tx_pa(1);
  a->delay_us(200000);                                     /* its bias settles */
  if (!r) r = talk(a, c, s);
  mic_stop(&c->mic);
  a->led(0);
  /* If the radio's time-out ended the over, it is receiving by now: PA and transmitter stay as they are. */
  i = (unsigned)keyed(a);
  if (i) a->tx_pa(0);
  a->fd_write(0x59, 0x00f8), a->fd_write(0x3f, 0), a->fd_write(0x02, 0);
  for (n = REGS; n-- > 0;) a->fd_write(regs[n], was[n]);
  if (i) a->fd_write(0x30, 0xc1fa);
  a->tx_off();
  return r;
}

int k6_main(const k6_api_t *a) {
  uint32_t bytes = 0, idle = 0, at = spare(&idle);
  sl_engine_t *s = (sl_engine_t *)a->scratch(&bytes);
  slim_enc_t *e = (slim_enc_t *)(uintptr_t)at;
  live_t c;
  unsigned i;
  int r;
  const char *why = "SET MODE TO SOTTO";
  if (bytes < sizeof *s + sizeof(half_t) * RING || idle + SP_SKIP < sizeof *e) why = "NOT ENOUGH MEMORY";
  else if (sio_init(&c.io, a)) why = "NO SOTTO TABLES";
#ifndef SV_BENCH_MS
  else if (!(a->tx_pa(2) & 1)) {}
#endif
  else {
    c.a = a, c.enc = e, c.mic.ring = 0;
    slim_enc_init(e), e->io = &c.io, e->ring = (half_t *)(void *)(s + 1);
    memset(e->ring, 0, sizeof(half_t) * RING);
    r = over(a, &c, s);
    for (i = 0; i < idle / 4u; i++) ((uint32_t *)(uintptr_t)at)[i] = PAINT;
    return r;
  }
  a->lcd_text(2, why);
  a->lcd_flush();
  a->delay_us(2000000);
  return -2;
}
