/* Listen to USB or LSB on the K6 with a software receiver, one sideband at a time (ssb_rx_dsp.h).
 *
 * The radio's IF comes out of the RFIC on GP0 (REG_34 code 13), a comparator and TIM3 measure it, and the audio
 * goes to the speaker and the jack through PA11, as the voice prompts do. FD6818B only (chip ID 0x4829), narrow
 * filter, front-end gain held at SRX_GAIN (REG_13). Any key ends it. Receive only: it never keys, and it puts
 * back every register it changes.
 *
 * SRX_STEPS is a list of {hz, lsb, ms}: hz 0 is the VFO's frequency, ms 0 is for ever. After each step it says
 *   s <step> <sum of audio before the gain control> <samples> <gain> <doubtful readings> <late readings> <worst, clocks>
 * Returns 0, -2 no memory, -3 a key, -4 not receiving or another chip, -5 refused, -7 a timer is in use.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#include "../k6_mod.h"
#ifndef GT_DAC
#define GT_DAC 92u             /* the comparator threshold with the fewest doubtful readings on the bench K6 (84 to 118 tried) */
#endif
#define SB_BIAS 6
#include "ssb_live_gate.h"
#include "ssb_rx_dsp.h"
K6_MODULE_NAME("SSB RX");
#ifndef SRX_STEPS
#define SRX_STEPS {0, 0, 0}
#endif
#ifndef SRX_GAIN
#define SRX_GAIN 0x03ffu
#endif
#ifndef SRX_IF
#define SRX_IF 4250            /* the dial frequency in the IF, with REG_3D 0x2AAB and the narrow filter */
#endif
#define READ_EVERY 500u        /* clocks: four readings in a 48 kHz sample */
#define WORK_LONGEST 330       /* a part of sr_work(), clocks, with room to spare */
#define SPK (1u << 2)
#define TIM1 0x40012C00u
#define PWM_TOP 2000u

typedef struct { uint32_t hz; uint16_t lsb, ms; } step_t;
static const step_t steps[] = {SRX_STEPS};
static const uint8_t regs[] = {0x73, 0x7e, 0x13, 0x34, 0x33, 0x3d, 0x47};
#define REGS (sizeof regs)

typedef struct { uint32_t apb2, moder, ospeed, afrh, ccmr2, ccer, bdtr, amp; } pwm_saved_t;
typedef struct { sr_t sr; sb_t sb; uint32_t late, worst; } live_t;

static char *hex(char *p, uint32_t v, int n) {
  *p++ = ' ';
  while (n--) *p++ = "0123456789abcdef"[v >> (4 * n) & 15];
  return p;
}

/* PA11 = TIM1 channel 4, a 48 kHz carrier; PB2 the amplifier (midi.c) */
static void pwm_start(pwm_saved_t *s) {
  s->apb2 = GT(0x40021018u), s->moder = GT(0x48000000u), s->ospeed = GT(0x48000008u), s->afrh = GT(0x48000024u);
  s->amp = GT(0x48000414u) & SPK;
  GT(0x40021018u) = s->apb2 | 1u << 11;
  s->ccmr2 = GT(TIM1 + 0x1C), s->ccer = GT(TIM1 + 0x20), s->bdtr = GT(TIM1 + 0x44);
  GT(TIM1) = 0, GT(TIM1 + 0x0C) = 0, GT(TIM1 + 0x28) = 0, GT(TIM1 + 0x2C) = PWM_TOP - 1u, GT(TIM1 + 0x30) = 0;
  GT(TIM1 + 0x40) = PWM_TOP / 2u;
  GT(TIM1 + 0x1C) = (s->ccmr2 & ~0xFF00u) | 6u << 12 | 1u << 11, GT(TIM1 + 0x20) = 1u << 12;
  GT(TIM1 + 0x14) = 1, GT(TIM1 + 0x10) = 0;
  GT(0x48000024u) = (s->afrh & ~(15u << 12)) | 2u << 12;
  GT(0x48000008u) = s->ospeed | 3u << 22;
  GT(0x48000000u) = (s->moder & ~(3u << 22)) | 2u << 22;
  GT(TIM1) = 1u << 7 | 1u, GT(TIM1 + 0x44) = s->bdtr | 1u << 15;
}
static void pwm_stop(const pwm_saved_t *s) {
  GT(TIM1 + 0x44) = s->bdtr & ~(1u << 15);
  GT(TIM1) = 0, GT(TIM1 + 0x20) = s->ccer, GT(TIM1 + 0x1C) = s->ccmr2;
  GT(0x48000000u) = s->moder, GT(0x48000008u) = s->ospeed, GT(0x48000024u) = s->afrh;
  GT(0x40021018u) = s->apb2;
}

/* TIM3 and TIM15 at a moment when the stream is low */
static inline void read_low(uint32_t *a, uint32_t *t) {
  uint32_t m, y;
  __asm volatile("mrs %0, primask\n cpsid i\n1: ldr %1, [%4]\n ldr %2, [%4]\n cmp %1, %2\n bne 1b\n ldr %3, [%5]\n msr primask, %0"
                 : "=&l"(m), "=&l"(y), "=&l"(*a), "=&l"(*t) : "l"(GT_CNTR + 0x24), "l"(GT_TIME + 0x24) : "cc", "memory");
}

/* Receive for ms (0: until a key). 0, or -3 for a key. */
static int listen(const k6_api_t *k, live_t *v, uint32_t ms) {
  uint32_t a, t, n = 0, end = ms * 48u, six = 0;
  int32_t from = 0, slope = 0, x;
  uint16_t due = (uint16_t)(GT(GT_TIME + 0x24) + 600u);
  GT(TIM1 + 0x24) = 0;                          /* so that the output is written 0.6 of the way through its period */
  v->late = v->worst = 0, v->sb.doubt = 0, v->sr.power = v->sr.count = 0;
  while (!end || n < end) {
    int32_t left = (int16_t)(due - (uint16_t)GT(GT_TIME + 0x24));
    if (left > WORK_LONGEST) { sr_work(&v->sr); left = (int16_t)(due - (uint16_t)GT(GT_TIME + 0x24)); if (left > WORK_LONGEST) continue; }
    if (left < 0) { v->late++; if ((uint32_t)-left > v->worst) v->worst = (uint32_t)-left; }
    while ((int16_t)(due - (uint16_t)GT(GT_TIME + 0x24)) > 0) {}
    read_low(&a, &t);
    due = (uint16_t)(due + READ_EVERY);
    if (!sb_take(&v->sb, (uint16_t)a, (uint16_t)t, &x)) continue;
    sr_in(&v->sr, x);
    from += slope;                              /* a straight line between audio samples */
    GT(TIM1 + 0x40) = (uint32_t)((int32_t)(PWM_TOP / 2u) + (from >> 13));
    if (++six == 6u) {
      six = 0;
      slope = ((v->sr.out * 230 - from) * 171) >> 10;   /* 32767 is 920 of the carrier's 1000; 171 / 1024 is a sixth */
      sr_round(&v->sr);
    }
    n++;
    if (!(n & 8191u)) {                         /* 6 times a second: a key check holds the CPU for 45 us */
      k->ticks();
      if (n == 8192u) v->sb.doubt = v->late = v->worst = 0, v->sr.power = v->sr.count = 0;   /* settled: count from here */
      if (k->level >= 4 && k->key_poll()) return -3;
    }
  }
  return 0;
}

int k6_main(const k6_api_t *k) {
  uint16_t s[REGS];
  uint32_t bytes = 0, i, j, home = k->rx_hz(), wide = k->fd_read(0x43) == 0x3028u;
  live_t *v = k->scratch(&bytes);
  gate_saved_t gate;
  pwm_saved_t pwm;
  char line[61], *p;
  int r = 0;
  if (k->abi != 1 || bytes < sizeof *v) return -2;
  if (k->fd_read(0x30) != 0xbff1u || k->fd_read(0x00) != 0x4829u) return -4;
  if (GT(TIM1) & 1u && GT(0x40021018u) & 1u << 11) return -7;
  for (i = 0; i < REGS; i++) s[i] = k->fd_read(regs[i]);
  if (gate_start(&gate)) return -7;
  pwm_start(&pwm);
#ifdef SRX_QUIET                /* bench: no output, to see what it does to the IF */
  GT(TIM1) = 0;
#else
  GT(0x48000418u) = SPK;
#endif
  for (j = 0; j < sizeof steps / sizeof steps[0] && !r; j++) {
    k->tune(steps[j].hz ? steps[j].hz : home, 0);
    k->fd_write(0x47, s[6] & ~0x0F00u);
    k->fd_write(0x73, s[0] | 0x10u);            /* no AFC: it would chase the voice */
    k->fd_write(0x3d, 0x2aabu);
    k->fd_write(0x7e, (uint16_t)((s[1] & 0x0fffu) | 0xb000u));
    k->fd_write(0x13, SRX_GAIN);
    k->fd_write(0x34, (uint16_t)((s[3] & ~15u) | 13u));
    if (k->fd_write(0x33, s[4] & ~0x0100u)) { r = -5; break; }
    k->delay_us(30000);
    sr_init(&v->sr, SRX_IF, steps[j].lsb);
    for (i = 0; i < sizeof v->sb / 4; i++) ((volatile uint32_t *)(void *)&v->sb)[i] = 0;
    v->sb.bias = SB_BIAS * 256;
    r = listen(k, v, steps[j].ms);
    GT(TIM1 + 0x40) = PWM_TOP / 2u;
    p = line, *p++ = 's';
    p = hex(p, j, 2), p = hex(p, v->sr.power, 8), p = hex(p, v->sr.count, 5), p = hex(p, v->sr.gain, 6);
    p = hex(p, v->sb.doubt, 5), p = hex(p, v->late, 5), p = hex(p, v->worst, 4);
    *p = 0, k->say(line);
  }
  if (!pwm.amp) GT(0x48000428u) = SPK;
  pwm_stop(&pwm);
  gate_stop(&gate);
  for (i = REGS; i--;) k->fd_write(regs[i], s[i]);
  k->tune(home, wide);
  return r;
}
