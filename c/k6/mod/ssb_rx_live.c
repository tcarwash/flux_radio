/* Listen to USB or LSB on the K6 with a software receiver, one sideband at a time (ssb_rx_dsp.h).
 *
 * The radio's IF comes out of the RFIC on GP0 (REG_34 code 13), a comparator and TIM3 measure it, and the audio
 * goes to the speaker and the jack through PA11, as the voice prompts do. FD6818B only (chip ID 0x4829), narrow
 * filter. The front end is held at full gain (REG_13) and stepped down while a strong signal fills the IF.
 * Receive only: it never keys, and it puts back every register it changes.
 *
 * Keys: UP and DOWN tune, * switches USB and LSB, # the step (10, 100, 1,000 Hz), EXIT leaves; on an image
 * without the module screen any key leaves. The VFO itself does not move.
 *
 * SRX_STEPS is a list of {hz, lsb, ms}: hz 0 is the VFO's frequency, ms 0 is until a key. After each step it says
 *   s <reader's bias, step, RF gain step> <sum of audio before the gain control> <samples> <gain> <doubtful readings> <unfinished samples; the latest reading, in clocks>
 * Returns 0, -2 no memory, -4 not receiving or another chip, -5 refused, -7 a timer is in use.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#include "k6ui.h"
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
#ifndef SRX_GAINS
#define SRX_GAINS 0x03ffu, 0x03beu, 0x033eu, 0x027bu, 0x007au    /* about 0, -8, -13, -33 and -45 dB */
#endif
#ifndef SRX_HOT
#define SRX_HOT 9000           /* IF peak, of 16000: less gain above, more once below SRX_COLD for a second */
#endif
#ifndef SRX_COLD
#define SRX_COLD 700
#endif
#ifndef SRX_IF
#define SRX_IF 4250            /* the dial frequency in the IF, with REG_3D 0x2AAB and the narrow filter */
#endif
#define READ_EVERY 500u        /* clocks: four readings in a 48 kHz sample */
#ifndef WORK_LONGEST
#define WORK_LONGEST 200       /* start a part of sr_work() with this many clocks left. One has to fit after every reading,
                                * or the filters never finish; a reading that is a little late does no harm (its time is read too) */
#endif
#define SPK (1u << 2)
#define TIM1 0x40012C00u
#define PWM_TOP 2000u

typedef struct { uint32_t hz; uint16_t lsb, ms; } step_t;
static const step_t steps[] = {SRX_STEPS};
static const uint8_t regs[] = {0x73, 0x7e, 0x13, 0x34, 0x33, 0x3d, 0x47};
#define REGS (sizeof regs)

static const uint32_t pwm_regs[] = {TIM1 + 0x44, TIM1 + 0x20, TIM1 + 0x1C, 0x48000000u, 0x48000008u, 0x48000024u};
typedef struct { uint32_t apb2, amp, r[6]; } pwm_saved_t;
typedef struct {
  sr_t sr;
  sb_t sb;
  uint32_t late, worst, hz, lsb, step, calm;
  int32_t peak;
  uint8_t gain, asked;             /* the front end's step; the keypad's rows are driven */
  uint16_t saved[REGS];
  ui_t ui;
} live_t;
static const uint16_t gains[] = {SRX_GAINS};

/* PA11 = TIM1 channel 4, a 48 kHz carrier; PB2 the amplifier (midi.c) */
static void pwm_start(pwm_saved_t *s) {
  volatile uint32_t *t = (volatile uint32_t *)TIM1, *a = (volatile uint32_t *)0x48000000u;
  uint32_t i;
  s->amp = GT(0x48000414u) & SPK, s->apb2 = GT(0x40021018u);
  GT(0x40021018u) = s->apb2 | 1u << 11;
  for (i = 0; i < 6u; i++) s->r[i] = GT(pwm_regs[i]);
  t[0] = 0, t[3] = 0, t[0x28 / 4] = 0, t[0x2C / 4] = PWM_TOP - 1u, t[0x30 / 4] = 0;
  t[0x40 / 4] = PWM_TOP / 2u;
  t[0x1C / 4] = (t[0x1C / 4] & ~0xFF00u) | 6u << 12 | 1u << 11, t[0x20 / 4] = 1u << 12;
  t[0x14 / 4] = 1, t[0x10 / 4] = 0;
  a[0x24 / 4] = (a[0x24 / 4] & ~(15u << 12)) | 2u << 12;
  a[2] |= 3u << 22;
  a[0] = (a[0] & ~(3u << 22)) | 2u << 22;
  t[0] = 1u << 7 | 1u, t[0x44 / 4] |= 1u << 15;
}
static void pwm_stop(const pwm_saved_t *s) {
  uint32_t i;
  GT(TIM1) = 0;
  for (i = 0; i < 6u; i++) GT(pwm_regs[i]) = s->r[i];   /* (TIM1 was not running: k6_main checked) */
  GT(0x40021018u) = s->apb2;
}

/* TIM3 and TIM15 at a moment when the stream is low. A signal too strong for the converter holds it high for long,
 * so give up after a dozen tries: waiting for ever here, with interrupts off, froze the radio. */
static inline void read_low(uint32_t *a, uint32_t *t) {
  uint32_t m, y, left = 12;
  __asm volatile("mrs %0, primask\n cpsid i\n1: ldr %1, [%5]\n ldr %2, [%5]\n subs %4, #1\n beq 2f\n cmp %1, %2\n bne 1b\n"
                 "2: ldr %3, [%6]\n msr primask, %0"
                 : "=&l"(m), "=&l"(y), "=&l"(*a), "=&l"(*t), "+&l"(left) : "l"(GT_CNTR + 0x24), "l"(GT_TIME + 0x24) : "cc", "memory");
}

static int tune(const k6_api_t *k, live_t *v) {
  const uint16_t *s = v->saved;
  k->tune(v->hz, 0);
  k->fd_write(0x47, s[6] & ~0x0F00u);           /* the chip's own audio off */
  k->fd_write(0x73, s[0] | 0x10u);              /* no AFC: it would chase the voice */
  k->fd_write(0x3d, 0x2aabu);
  k->fd_write(0x7e, (uint16_t)((s[1] & 0x0fffu) | 0xb000u));
  k->fd_write(0x13, gains[v->gain]);
  k->fd_write(0x34, (uint16_t)((s[3] & ~15u) | 13u));
  if (k->fd_write(0x33, s[4] & ~0x0100u)) return -5;
  sr_tune(&v->sr, SRX_IF, (int)v->lsb);
  return 0;
}

static void show(live_t *v) {
  char l[24], *p;
  uint32_t mhz = ui_udiv(v->hz, 1000000u);
  p = ui_dec(l, mhz, 1), *p++ = '.', ui_dec(p, ui_udiv(v->hz - mhz * 1000000u, 10u), 5);
  ui_text(&v->ui, 1, l);
  ui_text(&v->ui, 2, v->lsb ? "LSB" : "USB");
  ui_dec(ui_put(l, "STEP "), v->step, 1);
  ui_text(&v->ui, 3, l);
  ui_now(&v->ui);
}

/* 1: leave. 0 otherwise, after acting on the key; *moved: the receiver was held up */
static int key(const k6_api_t *k, live_t *v, int *moved) {
  int c;
  if (!v->ui.on) return k->level >= 4 && k->key_poll();
#ifdef SRX_VIRTUAL                /* bench: the keys the cable holds (k6_live.py's order) */
  c = k->key_poll();
  c = c < 12 || c > 17 ? 0 : "*#MXUD"[c - 12];
  if (c == v->ui.key) c = 0;      /* still the same press */
  else v->ui.key = (uint8_t)c;
#else
  c = ui_key(&v->ui);
#endif
  if (c == 'X') return 1;
  if (c == 'U') v->hz += v->step;
  else if (c == 'D') v->hz -= v->step;
  else if (c == '*') v->lsb ^= 1u;
  else if (c == '#') v->step = v->step == 10u ? 100u : v->step == 100u ? 1000u : 10u;
  else return 0;
  GT(TIM1 + 0x40) = PWM_TOP / 2u;
  tune(k, v), show(v);
  return *moved = 1, 0;
}

/* Is any key down? The rows are driven in one call and the columns read in the next, so nobody waits for them. */
static int touched(live_t *v) {
  int down = 0;
  if (v->asked) {
    down = (GT(UI_GPIOC + 0x10) & 3u << 13) != 3u << 13 || !(GT(UI_GPIOF + 0x10) & 1u << 6) || !(GT(UI_GPIOB + 0x10) & 1u << 14);
    GT(UI_GPIOB + 0x18) = UI_ROWS_B;
  } else GT(UI_GPIOB + 0x28) = UI_ROWS_B;
  v->asked ^= 1u;
  return down || km_power_switch_off();
}

static void front_end(const k6_api_t *k, live_t *v) {
  if (v->peak > SRX_HOT && v->gain + 1u < sizeof gains / sizeof gains[0]) k->fd_write(0x13, gains[++v->gain]);
  else if (v->peak > SRX_COLD) v->calm = 0;
  else if (v->gain && ++v->calm > 90u) v->calm = 0, k->fd_write(0x13, gains[--v->gain]);
  v->peak = 0;
}

static void report(const k6_api_t *k, live_t *v, uint32_t j) {
  char line[61], *p = line;
  uint32_t said[6], n;
  said[0] = (uint32_t)v->sb.bias << 16 | j << 4 | v->gain, said[1] = v->sr.power, said[2] = v->sr.count, said[3] = v->sr.gain;
  said[4] = v->sb.doubt, said[5] = v->late << 16 | v->worst;
#ifdef SRX_TALK                   /* what makes the sound: port B out (PB2) */
  said[2] = GT(0x48000414u), said[4] = v->late << 16 | v->worst;
#endif
  *p++ = 's';
  for (n = 0; n < 48u; n++) {
    if (!(n & 7u)) *p++ = ' ';
    *p++ = "0123456789abcdef"[said[n >> 3] >> (28u - 4u * (n & 7u)) & 15u];
  }
  *p = 0, k->say(line);
}

/* Receive for ms (0: until a key). 0, or 1 for a key. */
static int listen(const k6_api_t *k, live_t *v, uint32_t ms) {
  uint32_t a, t, n = 0, end = ms * 48u, six = 0, held = 0;
  int32_t from = 0, slope = 0, x;
  uint16_t due = (uint16_t)(GT(GT_TIME + 0x24) + 600u);
  GT(TIM1 + 0x24) = 0;                          /* so that the output is written 0.6 of the way through its period */
  while (!end || n < end) {
    int32_t left = (int16_t)(due - (uint16_t)GT(GT_TIME + 0x24));
    if (left > WORK_LONGEST) { sr_work(&v->sr); continue; }
    if (left < 0) { if ((uint32_t)-left > v->worst) v->worst = (uint32_t)-left; }
    while ((int16_t)(due - (uint16_t)GT(GT_TIME + 0x24)) > 0) {}
    read_low(&a, &t);
    due = (uint16_t)(due + READ_EVERY);
    if (!sb_take(&v->sb, (uint16_t)a, (uint16_t)t, &x)) continue;
    if (sr_abs(x) > v->peak) v->peak = sr_abs(x);
    sr_in(&v->sr, x);
    from += slope;                              /* a straight line between audio samples */
    GT(TIM1 + 0x40) = (uint32_t)((int32_t)(PWM_TOP / 2u) + (from >> 13));
    if (++six == 6u) {
      six = 0;
      slope = ((v->sr.out * 230 - from) * 171) >> 10;   /* 32767 is 920 of the carrier's 1000; 171 / 1024 is a sixth */
      if (v->sr.turn < SR_TURNS) v->late++;     /* the filters did not finish: broken sound */
      sr_round(&v->sr);
    }
    n++;
    if (n == 8192u) v->sb.doubt = v->late = v->worst = 0, v->sr.power = v->sr.count = 0;   /* settled: count from here */
    if ((n & 511u) == 100u) {                   /* 94 times a second */
#ifdef SRX_VIRTUAL
      held = !(n & 0x1fffu & ~1023u), touched(v);
#else
      if (touched(v)) held = 40;
#endif
      front_end(k, v);
    }
#ifdef SRX_TALK                   /* bench: a report every 1.4 s, which costs a click */
    if ((n & 0xffffu) == 300u) report(k, v, (uint32_t)v->peak >> 4);
#endif
    if ((n & 1023u) == 612u) {
      int moved = 0;
      if (held) {                               /* a key is or was down: read which, and see it let go */
        held--;
        if (key(k, v, &moved)) return 1;
      } else if ((n & 0xffffu) == 612u) {       /* every 1.4 s: the firmware's clock needs it, and a key from the cable leaves */
        k->ms();
        if (k->level >= 4 && k->key_poll() > 1) return 1;
      }
      if (moved) {
        due = (uint16_t)(GT(GT_TIME + 0x24) + 600u), six = 0, from = slope = 0;
        sr_round(&v->sr);
      }
    }
  }
  return 0;
}

static void zero(void *p, uint32_t bytes) {
  volatile uint32_t *w = p;
  for (; bytes; bytes -= 4u) *w++ = 0;
}

int k6_main(const k6_api_t *k) {
  uint32_t bytes = 0, i, j, home = k->rx_hz(), wide = k->fd_read(0x43) == 0x3028u;
  live_t *v = k->scratch(&bytes);
  gate_saved_t gate;
  pwm_saved_t pwm;
  int r = 0;
  if (k->abi != 1 || bytes < sizeof *v) return -2;
  if (k->fd_read(0x30) != 0xbff1u || k->fd_read(0x00) != 0x4829u) return -4;
  if (GT(TIM1) & 1u && GT(0x40021018u) & 1u << 11) return -7;
  zero(v, sizeof *v);
  for (i = 0; i < REGS; i++) v->saved[i] = k->fd_read(regs[i]);
  if (gate_start(&gate)) return -7;
  pwm_start(&pwm);
#ifndef SRX_QUIET                 /* bench: no output, to see what it does to the IF */
  GT(0x48000418u) = SPK;
#endif
  v->step = 100u;
  ui_begin(&v->ui, k, "SSB RECEIVE", "");
#ifndef SRX_TALK                  /* (no room for both) */
  ui_text(&v->ui, 5, "UP DOWN * USB/LSB #ST");
#endif
  for (j = 0; j < sizeof steps / sizeof steps[0]; j++) {
    v->hz = steps[j].hz ? steps[j].hz : home, v->lsb = steps[j].lsb;
    v->gain = 0;
    sr_init(&v->sr, SRX_IF, (int)v->lsb);
    zero(&v->sb, sizeof v->sb);
    v->sb.bias = SB_BIAS * 256;
    r = tune(k, v);
    if (r) break;
    show(v);
    k->delay_us(30000);
    i = (uint32_t)listen(k, v, steps[j].ms);
    GT(TIM1 + 0x40) = PWM_TOP / 2u, GT(UI_GPIOB + 0x18) = UI_ROWS_B, v->asked = 0;
    report(k, v, j);
    if (i) break;
  }
  if (!pwm.amp) GT(0x48000428u) = SPK;
  pwm_stop(&pwm);
  gate_stop(&gate);
  for (i = REGS; i--;) k->fd_write(regs[i], v->saved[i]);
  k->tune(home, wide);
  return r;
}
