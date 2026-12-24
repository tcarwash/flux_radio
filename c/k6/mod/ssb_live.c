/* Live SSB transmit: the microphone, as USB on 446 MHz, with the PA on. Dummy load only; needs
 * the K6_SSB_PAON_BENCH + K6_SSB_MIC lab host. Build with -DSL_TABLES='"..."' naming a table
 * header from tools/ssb_live_tables.py. SL_SECONDS_X10 bounds the transmission.
 *
 * The carrier's phase comes from the held-FSK trick of ssb_polar_paon.h (REG_70) and its
 * amplitude from REG_36, both worked out here from the mic's samples, one slot at a time.
 * SPDX-License-Identifier: MIT */
#ifndef K6_MODULE_LEVEL
#define K6_MODULE_LEVEL 3
#endif
#include "../k6_mod.h"
#include SL_TABLES
#define GT_STEP (96000000u / SL_RATE / SL_K)
#define GT_GAIN ((int32_t)(46000u / GT_STEP))
#ifdef SL_DENOISE
#define GT_SMALL
#endif
#include "ssb_live_gate.h"
#define SL_POLL(mic) gate_poll((gate_mic_t *)(mic))
#include "ssb_live_dsp.h"
/* SL_DENOISE: hiss suppression first; needs a table made with a lower --quiet and --peak-min. */
#ifdef SL_DENOISE
#include "ssb_live_dn.h"
#define SL_VOICE(v) (v)->clean
#else
#define SL_VOICE(v) (v)->in
#endif
#ifndef SL_SECONDS_X10
#define SL_SECONDS_X10 30u
#endif
/* Mic gain, both stages at full: bits 15-11, and bits 2-0, which the chip leaves at 5. The second
 * stage lifts the voice 7.5 dB and the converter's own noise not at all. */
#ifndef SL_REG18
#define SL_REG18 0xf807u
#endif
/* The voice's dial is 1200 Hz above the carrier, since the phase can only be moved from below, and the bench K6
 * runs about 300 Hz high against a TH-D74. Lower the carrier by both, so that the voice sits at the frequency on the
 * radio's screen. The chip takes frequency registers only as it keys up, and the host writes REG_38 itself, so
 * use the crystal register: 84.8 Hz a step at 446 MHz (docs/k6-own-fsk.md), a larger value is lower. */
#ifndef SL_XTAL
#define SL_XTAL 18u
#endif
#ifndef SL_FREQ_OK
#define SL_FREQ_OK(hz) ((hz) == 446000000u)
#endif
#ifndef SL_XTAL_STEPS
#define SL_XTAL_STEPS(hz) SL_XTAL
#endif
#define SLOTS (SL_SECONDS_X10 * SL_RATE / 10u)
#define SLOT SL_SLOT                  /* TIM17 counts, 16 MHz */
#define EARLY 1200u                  /* clocks from a slot's last mic sample to its end */
#define TICKS() ((uint16_t)GT(0x40014824u))
#define REST ((uint16_t)(SL_REST_APC << 8 | sl_drv[SL_CODES - 1]))

/* SL_PA_OFF: everything but the PA, for timing. */
#ifdef SL_PA_OFF
#define SL_AIR(w) ((void)(w), SL_OFF)
#else
#define SL_AIR(w) (w)
#endif

/* SL_LOG: keep the commands of up to SL_LOG slots from SL_LOG_AT on and print them afterwards. */
#ifndef SL_LOG
#define SL_LOG 0u
#endif
#ifndef SL_LOG_AT
#define SL_LOG_AT 3000u
#endif

typedef struct {
  sl_t dsp;
  gate_mic_t mic;
  gate_saved_t was;
  int16_t in[SL_K];
#ifdef SL_DENOISE
  dn_t dn;
  int16_t clean[SL_K];
#endif
#if SL_LOG
  uint16_t log[SL_LOG];      /* ((APC target - 0x36) * 12 + driver code number) * 97 + gain */
#endif
} live_t;

static const uint8_t regs[] = {0x3f, 0x58, 0x59, 0x5a, 0x5b, 0x5c, 0x5d, 0x70, 0x72, 0x18, 0x7d, 0x50, 0x34, 0x33, 0x43};
static const uint16_t vals[] = {0x8000, 0x00e1, 0x0008, 0xffff, 0xffff, 0x5625, 0x4100, 0x0080, 0x3065};
/* The phase trick rides on an FSK packet of ones: at this bit rate its 66 bytes outlast the 2 min
 * over. When it ran out after about 5 s, the carrier jumped 5 kHz down. */
#ifndef SL_FSK_BAUD
#define SL_FSK_BAUD 0x0020u
#endif
#define FSK_REGS 9u
#define REGS 15u
/* The transmit filter (wide or narrow) shapes the phase commands too: on the bench K6 speech is clear through the
 * wide one and plain noise through the narrow one. The radio keys with whichever was used last, not the VFO's: a
 * module's tune(hz, 0) leaves it narrow until the radio restarts. So set it here. Not measured on the 0x4819,
 * which keeps the radio's own. */
#ifndef SL_FILTER
#define SL_FILTER 0x3028u
#endif

static int keyed(const k6_api_t *a) { return (a->fd_read(0x30) & 2u) != 0; }
/* SL_PTT (ssb_talk.c): stop when the PTT is let go. PA10, low when held; it is the cable's data line too. */
#ifdef SL_PTT
#ifndef RELEASED
#define RELEASED() ((GT(0x48000010u) >> 10 & 1u) != 0)
#endif
#define LAMP(on) a->led(on)
#else
#define RELEASED() 0
#define LAMP(on) (void)0
#ifndef SL_KEEP
#define SL_KEEP(a, stats) (void)0
#endif
#endif
/* One stray reading of the line or the keypad (RF near the radio) is not a release. */
static int let_go(const k6_api_t *a) {
  unsigned n = 0;
  while (RELEASED()) {
    if (n++ == 20) return 1;
    a->delay_us(1000);
  }
  return 0;
}
static int safe(const k6_api_t *a) { return keyed(a) && !a->key_down() && !km_power_switch_off() && !let_go(a); }
static int hold(const k6_api_t *a, unsigned us) {
  while (us) {
    unsigned n = us > 2000u ? 2000u : us;
    if (!safe(a)) return -1;
    a->delay_us(n);
    us -= n;
  }
  return 0;
}
static int cmd(const k6_api_t *a, uint8_t r, uint16_t v) { return !safe(a) || a->fd_write(r, v) || !keyed(a); }
static int wr(const k6_api_t *a, uint8_t r, uint16_t v) { return cmd(a, r, v) || a->fd_read(r) != v; }

static char *hex(char *p, uint32_t v, unsigned digits) {
  while (digits--) *p++ = "0123456789abcdef"[v >> (4 * digits) & 15];
  *p++ = ' ';
  return p;
}

/* All five keypad rows low at once (~3 us), read the four columns (PC13, PC14, PF6, PB14;
 * side keys read low with no row driven), and restore the rows idle high. Matches Aura's
 * non-lean mod_key_poll() without key_down()'s 95 us six-row scan (even on lean lab images). */
static int fast_key_down(void) {
  uint16_t t0;
  int down;
  GT(0x48000428u) = 0x0E11u;                       /* GPIOB BRR: PB0, PB4, PB9, PB10, PB11 low */
  t0 = gate_now();
  while ((uint16_t)(gate_now() - t0) < 300u) {}    /* ~3.1 us settle at 96 MHz */
  down = ((GT(0x48000810u) & 0x6000u) != 0x6000u) ||
         !(GT(0x48001410u) & (1u << 6)) ||
         !(GT(0x48000410u) & (1u << 14));
  GT(0x48000418u) = 0x0E11u;                       /* GPIOB BSRR: rows idle high */
  return down;
}

/* TIM17 as a free 16 MHz clock beside the mic's timers. */
static int clocks_on(live_t *v) {
  if ((GT(GT_RCC + 0x18) & 1u << 18) || gate_start(&v->was)) return -1;
  GT(GT_RCC + 0x18) |= 1u << 18;
  GT(0x40014828u) = 5, GT(0x4001482Cu) = 0xFFFF, GT(0x40014814u) = 1, GT(0x40014800u) = 1;
  return 0;
}
static void clocks_off(live_t *v) {
  GT(GT_RCC + 0x0C) |= 1u << 18, GT(GT_RCC + 0x0C) &= ~(1u << 18);
  gate_stop(&v->was);
}

/* PA off with the smallest driver: the host's off value (SL_OFF) still leaks a carrier about 18 dB
 * under the voice, this one does not. Used before the voice and between words. */
/* The Orange's 0x4819 host allows only its own off value, 0x7f, and that leaks more than the lowest gated word: a
 * tone before the voice and a pop after it. So the Orange mutes with that word instead. */
/* mic bias settling after the FSK set-up, which itself takes over 100 ms with the mic already on */
#ifndef SL_SETTLE_US
#define SL_SETTLE_US 40000u
#endif
#if SL_CHIP == 0x4829
#define SL_MUTE 0x0002u
#else
#define SL_MUTE ((uint16_t)(SL_REST_APC << 8 | sl_drv[SL_CODES - 1]))
#endif
/* slots of quiet before muting, so that word ends and short gaps stay on the air */
#ifndef SL_HANG
#define SL_HANG (SL_RATE * 2u / 5u)
#endif

/* Talk until the time is up or a key is pressed. Returns 96 when it ran to the end. */
static int talk(const k6_api_t *a, live_t *v, uint32_t stats[4]) {
  gate_mic_t *m = &v->mic;
  uint16_t due = (uint16_t)(TICKS() + SLOT), last = SL_MUTE, word = SL_MUTE, next = SL_MUTE;
  uint32_t i, k, busy = 0, late = 0, quiet = SL_HANG;
#ifdef SL_SHORT
  uint32_t short_of = 0;               /* frames whose work wasn't done in time */
#endif
  uint8_t gain = 0;
#ifdef SL_PTT
  uint32_t open = 0, keys = 0;
#endif
  m->n = 0, m->dc = 0, m->worst = 0;
  m->last = gate_read();
  m->next = (uint16_t)(m->last.t + GT_STEP - EARLY);
  for (i = 0; i < SLOTS; i++, due = (uint16_t)(due + SLOT)) {
    uint16_t over;
    over = (uint16_t)(TICKS() - due);
    if ((int16_t)over > (int32_t)late) late = over;   /* the latest a slot began, 1/16 us */
    while ((int16_t)(TICKS() - due) < 0) gate_poll(m);
    over = (uint16_t)(TICKS() - due);
    if (over > 3u * SLOT) { stats[0] = over, stats[1] = i, stats[2] = busy, stats[3] = late; return -8; }
    if (a->fd_write(0x70, (uint16_t)(0x80u | gain))) return -12;
    while (m->n < (i + 1u) * SL_K) gate_poll(m);
    for (k = 0; k < SL_K; k++) v->in[k] = m->out[(i * SL_K + k) & (GT_RING - 1)];
#define AMPLITUDE() do { \
      while ((int16_t)(TICKS() - due) < (int16_t)SL_AM_AT) gate_poll(m); \
      if (word != last && a->fd_write(0x36, SL_AIR(word))) return -11; \
      last = word; \
    } while (0)
    if (SL_AM_AT < SLOT * 2u / 5u) AMPLITUDE();      /* before the work, or once it is done */
    if (i >= 2) {
      sl_step(&v->dsp, SL_VOICE(v), &gain, &next);
#if SL_LOG
      if (i - SL_LOG_AT < SL_LOG) {
        unsigned c = 0;
        while (sl_drv[c] != (next & 255u)) c++;
        v->log[i - SL_LOG_AT] = (uint16_t)((((next >> 8) - 0x36u) * 12u + c) * 97u + gain);
      }
#endif
      quiet = v->dsp.near < SL_QUIET ? quiet + 1u : 0;
#ifdef SL_SWEEP
      /* Measuring a radio's mic hiss, from the second second on: lowest and highest of the held
       * level, and its mean over about a second. */
      if (i >= 4096u) {
        uint32_t x = (uint32_t)v->dsp.near;
        if (i == 4096u) stats[0] = x, stats[1] = x, stats[2] = 0;
        if (x < stats[0]) stats[0] = x;
        if (x > stats[1]) stats[1] = x;
        if (i >= 8192u && i < 12288u) stats[2] += x >> 8;
      }
#endif
      /* Not on the Orange: its off value leaks more than the gated PA puts out. */
      if (SL_CHIP == 0x4829u && quiet >= SL_HANG) next = SL_MUTE;
    }
#ifndef SL_DENOISE
    over = (uint16_t)(TICKS() - due);
    if (over > busy) busy = over;
#endif
    if (SL_AM_AT >= SLOT * 2u / 5u) AMPLITUDE();
    if (i >= 2) word = next;
#ifdef SL_DENOISE
    /* Once the slot's amplitude is out; the result is the next slot's voice. */
    for (k = 0; k < SL_K; k++) v->clean[k] = v->in[k];
    dn_io(&v->dn, v->clean);
    /* The host reads every 16th REG_36 back, which takes 80 us more: leave the work to other slots then. */
    if ((uint16_t)(TICKS() - due) < SL_AM_AT + 1000u) dn_work(&v->dn);
#ifdef SL_SHORT
    if ((v->dn.n & 31u) == 0 && v->dn.job < DN_JOBS) short_of++;
#endif
    over = (uint16_t)(TICKS() - due);
    if (over > busy) busy = over;
#endif
    /* Fast all-rows-low key check (~3.5 us); poll the mic first so a due sample is never delayed. */
#ifdef SL_PTT
    open = RELEASED() ? open + 1 : 0;
    if ((i & 63u) == 1u) gate_poll(m), keys = fast_key_down() ? keys + 1 : 0;
    if (km_power_switch_off() || open > SL_RATE / 25u || keys > 2) {
#ifndef SL_SWEEP
      stats[0] = open, stats[1] = i, stats[2] = keys, stats[3] = (uint32_t)v->dsp.peak >> 8;
#endif

      return -7;
    }
#else
    if (km_power_switch_off() || ((i & 63u) == 1u && (gate_poll(m), fast_key_down()))) return -7;
#endif
  }
#ifndef SL_SWEEP
  stats[0] = busy, stats[1] = late, stats[2] = m->worst;
#if defined(SL_SHORT)                 /* no room for it as a rule */
  stats[3] = short_of;
#elif !defined(SL_DENOISE)
  stats[3] = (uint32_t)v->dsp.peak >> 8;
#endif
#endif
  return 96;
}

#ifndef SL_BUSY
#define SL_BUSY(a) (KM_RSSI_DBM((a)->fd_read(0x67)) >= -90)
#endif
#ifndef SL_CAP
#define SL_CAP 127
#endif
int k6_main(const k6_api_t *a) {
  uint16_t saved[REGS], xtal, shift;
  uint32_t bytes = 0, stats[4] = {0, 0, 0, 0};
  live_t *v = (live_t *)(void *)a->scratch(&bytes);
  unsigned i;
  int r = -4, mod = 0, bad = 0;
  char line[61], *p = line;
  if (bytes < sizeof *v) return -2;
  if (a->abi != 1 || !SL_FREQ_OK(a->rx_hz()) || a->fd_read(0) != SL_CHIP || a->key_down() ||
      km_power_switch_off() || keyed(a) || (a->fd_read(0x3f) & 0xa000u) || SL_BUSY(a))
    return -1;
#ifdef SL_BANDS
  v->dsp.vhf = a->rx_hz() < 300000000u;
  v->dsp.cap = SL_CAP;
#endif
  sl_init(&v->dsp);
  v->dsp.mic = &v->mic;
#ifdef SL_DENOISE
  dn_init(&v->dn);
  v->dn.mic = &v->mic;
#endif
  shift = (uint16_t)SL_XTAL_STEPS(a->rx_hz());
#ifdef SL_RAMP
  v->dsp.lsb = SL_LSB;
  v->dsp.ramp = SL_RAMP(a->rx_hz(), shift) + (SL_LSB ? SL_LSB_RAMP : 0u);
#endif
  xtal = a->fd_read(0x3b);
  if (shift && a->fd_write(0x3b, (uint16_t)(xtal + shift))) return -5;
  if (a->tx_on(0x80000000u | (SL_SECONDS_X10 * 100u + 600u))) { /* bit 31: key muted */ a->fd_write(0x3b, xtal); return -3; }
  /* The host keys up with a plain carrier: turn the PA off at once, or it is a loud tone before the voice. */
#ifndef SL_KEY_US
#define SL_KEY_US 0u
#endif
  if (hold(a, SL_KEY_US) || a->tx_pa(0) || a->fd_read(0x36) != SL_OFF || a->fd_write(0x36, SL_MUTE) ||
      hold(a, 5000) || a->fd_read(0x36) != SL_MUTE) goto out;
  for (i = 0; i < REGS; i++) saved[i] = a->fd_read(regs[i]);
  mod = 1;
  /* The mic converter on, its gain up, and its bits on GP0. Leave REG_50 alone: its TX mute also
   * silences the FSK path that carries the phase, and in FSK mode the voice path adds nothing seen. */
  if ((SL_CHIP == 0x4829u && cmd(a, 0x43, SL_FILTER)) || cmd(a, 0x30, 0xc1fe) || cmd(a, 0x18, saved[9] | SL_REG18) ||
      cmd(a, 0x7d, saved[10] | 0x1fu) || cmd(a, 0x34, (uint16_t)((saved[12] & ~15u) | 12u)) ||
      cmd(a, 0x33, saved[13] & ~0x0100u)) goto out;
  if (cmd(a, 0x02, 0)) goto out;
  for (i = 0; i < FSK_REGS; i++)
    if (wr(a, regs[i], vals[i])) goto out;
  if (cmd(a, 0x59, 0x8008) || wr(a, 0x59, 0x0008)) goto out;
  for (i = 0; i < 33; i++)
    if (cmd(a, 0x5f, 0xffff)) goto out;
  /* Hold the FSK modulator on its "one" side: see ssb_polar_paon.h. */
  if (cmd(a, 0x59, 0x0808) || hold(a, 100000) || wr(a, 0x72, SL_FSK_BAUD) || wr(a, 0x70, 0x0080)) goto out;
  if (hold(a, SL_SETTLE_US)) goto out;      /* the mic's bias settles */
  if (clocks_on(v)) { r = -6; goto out; }
  LAMP(1);
  r = talk(a, v, stats);
  LAMP(0);
  clocks_off(v);
out:
  /* tx_pa(0) writes SL_OFF, which on the Orange is the pop: there only if muting fails. */
  i = (SL_CHIP == 0x4829u ? a->tx_pa(0) : a->fd_write(0x36, SL_MUTE) && a->tx_pa(0)) || !keyed(a);
  if (!i) a->fd_write(0x36, SL_MUTE);
  if (shift) a->fd_write(0x3b, xtal);  /* before the return to receive, which takes it */
  if (i) { a->tx_off(); return -20; }
  if (mod) {
    static const uint16_t stop[][2] = {{0x59, 0x0008}, {0x59, 0x8008}, {0x59, 0x0008}, {0x3f, 0}, {0x02, 0}};
    for (i = 0; i < 5; i++) bad |= a->fd_write((uint8_t)stop[i][0], stop[i][1]);
    for (i = REGS; i > 0; i--) {
      /* The 0x4819 host arms FSK receive in REG59: leave that to its own return to receive. */
      uint16_t s = SL_CHIP != 0x4829u && i == 3 ? 0x0008 : saved[i - 1];
      if (a->fd_write(regs[i - 1], s) || (SL_CHIP == 0x4829u && a->fd_read(regs[i - 1]) != s)) bad = 1;
    }
    a->fd_write(0x30, 0xc1fa);
  }
  a->tx_off();
  SL_KEEP(a, stats);
  for (i = 0; i < 4; i++) p = hex(p, stats[i], 6);
  *p = 0;
  a->say(line);
#if SL_LOG
  if (r == 96)
    for (i = 0; i < SL_LOG; i += 15) {
      unsigned j;
      for (p = line, j = i; j < i + 15 && j < SL_LOG; j++) p = hex(p, v->log[j], 4) - 1;
      *p = 0;
      a->say(line);
    }
#endif
  return bad && r == 96 ? -5 : r;
}
