/* SSB (USB) transmit with the radio's own mic, on 70 cm, and on 2 m where the tables have it. The ssb feature
 * pack installs it with its firmware (K6_SSB_TX=1). There PTT in USB mode runs it for one over, on the VFO's
 * transmit frequency and power, and the VFO screen stays: talk at the green light. From the menu it has a
 * screen of its own: hold PTT to talk, any other key leaves. User guide: docs/manual/ssb.md.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 7 /* PTT in USB mode looks for this level and the name below */
#define SL_PTT 1
#ifndef SL_SECONDS_X10
#define SL_SECONDS_X10 1190u /* the radio cuts a module off at 120 s, and at its own time-out */
#endif
#define SL_KEEP(a, stats) (void)0
/* UU_FAKE=n: a bench test from the cable, n overs as if PTT were held, then exit. */
#ifdef UU_FAKE
#define RELEASED() 0
#endif
/* The 70 cm tables were measured at 446 MHz. */
#define SL_UHF(hz) ((hz) >= 420000000u && (hz) <= 450000000u)
/* SL_2M is from the tables: 2 m needs a PA curve of its own. */
#define SL_BAND_OK(hz) (SL_2M(hz) || SL_UHF(hz))
/* The voice reaches 2.8 kHz above the dial and what leaks of the other sideband as far below: stay in the band. */
#define SL_EDGE 3000u
#define SL_FREQ_OK(hz) (SL_BAND_OK((hz) - SL_EDGE) && SL_BAND_OK((hz) + SL_EDGE))
/* The voice sits 1200 Hz above the carrier, and the bench K6 reads about hz / 1300000 high: take both off with
 * the crystal register, whose step is hz / 5200000 Hz (rounded to the nearest step). What the rounding leaves, up to
 * 43 Hz at 446 MHz, goes into the voice's phase instead (SL_RAMP). SL_LSB: lower sideband, see ssb_live_dsp.h. */
#ifndef SL_LSB
#define SL_LSB 0
#endif
#define SL_LOWER(hz) (1200u + udiv((hz), 1300000u) + (SL_LSB ? SL_LSB_HZ : 0u))
#define SL_XTAL_STEPS(hz) udiv(SL_LOWER(hz) * 10u + udiv((hz), 1040000u), udiv((hz), 520000u))
/* 1/1000 Hz too low, times 2^32 / SL_RATE / 1000 */
#define SL_RAMP(hz, steps) (((steps) * udiv((hz), 5200u) - SL_LOWER(hz) * 1000u) * (0xffffffffu / SL_RATE / 1000u))
/* a module has no divide routine */
static unsigned udiv(unsigned n, unsigned d) {
  unsigned q = 0, bit = 1;
  while (d <= n >> 1) d <<= 1, bit <<= 1;
  for (; bit; bit >>= 1, d >>= 1)
    if (n >= d) n -= d, q |= bit;
  return q;
}
#ifndef SL_TABLES
#define SL_TABLES "ssb_usb_tables.h"
#endif
#ifdef SL_SWEEP
/* Show min, max and mean of the held mic level for 20 s: "lo hi mean". */
#undef SL_KEEP
#define SL_KEEP(a, st) do { char f[] = "000 000 000"; unsigned v[3], n, w; \
    v[0] = (st)[0] >> 8, v[1] = (st)[1] >> 8, v[2] = (st)[2] >> 12; \
    for (n = 0; n < 3; n++) { unsigned x = v[n]; for (w = 3; w--;) { unsigned q = udiv(x, 10u); f[n * 4 + w] = (char)('0' + x - q * 10u); x = q; } } \
    (a)->lcd_text(3, f); (a)->lcd_text(4, "write these down"); (a)->lcd_flush(); \
    for (n = 0; n < 20000u; n++) (a)->delay_us(1000); } while (0)
#endif
#include "../k6_mod.h"
/* tx_pa(2): bit 0, PTT in USB mode asked for this over; bits 8-15, the PA target FM would use. FM looks at the
 * busy lock and not at the channel, so the first kind does too. */
static int start(const k6_api_t *a) { int v = a->tx_pa(2); return v < 0 ? 127 << 8 : v; }
#ifndef SL_CAP
#define SL_CAP (start(a) >> 8)
#endif
#define SL_BUSY(a) (!(start(a) & 1) && KM_RSSI_DBM((a)->fd_read(0x67)) >= -90)
#define k6_main ssb_live_take
#include "ssb_live.c"
#undef k6_main

#ifdef UU_FAKE
#define UU_STUCK() 1
#else
#define UU_STUCK() RELEASED()
#endif

K6_MODULE_NAME("SSB USB");

#ifndef SL_MENU
#define SL_MENU 1
#endif
#if SL_MENU
static void show(const k6_api_t *a, const char *s, const char *u) {
  char f[] = "USB 000.000 MHz";
  unsigned khz = udiv(a->rx_hz(), 1000u), i, d = 100000u;
  for (i = 4; i < 11; i++) {
    if (i == 7) continue;
    unsigned digit = udiv(khz, d);
    f[i] = (char)('0' + digit), khz -= digit * d, d = udiv(d, 10u);
  }
  a->lcd_text(0, f);
  a->lcd_text(1, "SSB");
  a->lcd_text(3, s);
  a->lcd_text(4, u);
  a->lcd_flush();
}

/* what an over came to: -7 PTT let go, 96 the time ran out, -1 refused before keying, -3 refused by the radio */
static int sent(int r) { return r == -7 || r == 96; }
static const char *verdict(const k6_api_t *a, int r) {
  if (sent(r)) return "Hold PTT to talk";
  if (!SL_FREQ_OK(a->rx_hz())) return "Not on this band";
  if (a->fd_read(0) != SL_CHIP) return "Wrong radio chip"; /* the other K6's build of this module */
  return r == -1 ? "Channel busy" : r == -3 ? "TX locked here" : "Did not send";
}

static int over(const k6_api_t *a) {
  char code[12];
  int r;
  show(a, "Wait for green", "");
  r = ssb_live_take(a);
  a->led(0);
  *hex(code, (uint32_t)r, 8) = 0;
  a->say(code);
  return r;
}

int k6_main(const k6_api_t *a) {
  unsigned down = 0, overs = 0;
  int r;
  char code[12];
  if (a->level < 7) return -3;
  /* PTT in USB mode: one over behind the VFO screen. The radio says so if nothing went out. */
  if (start(a) & 1) {
    r = ssb_live_take(a);
    a->led(0);
    return r;
  }
  show(a, "Hold PTT to talk", "Other key: exit");
  while (a->key_down() && !km_power_switch_off()) a->delay_us(1000);
  while (!km_power_switch_off() && !a->key_down()) {
#ifdef UU_FAKE
    if (overs >= UU_FAKE) break;
#endif
    a->delay_us(1000);
    down = RELEASED() ? 0 : down + 1;
    if (down < 50u) continue;
    down = 0, overs++;
    r = over(a);
    *hex(code, (uint32_t)r, 8) = 0;
    show(a, verdict(a, r), sent(r) ? "Other key: exit" : code);
    while (!UU_STUCK() && !km_power_switch_off()) a->delay_us(1000);
    a->delay_us(100000);
  }
  /* The radio's own PTT would transmit plain FM: never return with it held. */
  while (!UU_STUCK() && !km_power_switch_off()) a->delay_us(1000);
  return 96;
}
#else
/* SL_MENU 0: PTT in USB mode only, to save room. From the menu it just says so. */
int k6_main(const k6_api_t *a) {
  int r;
  if (a->level < 7) return -3;
#ifndef UU_FAKE
  if (!(start(a) & 1)) {
    a->lcd_text(3, "USB mode + PTT");
    a->lcd_flush();
    a->delay_us(2000000);
    return 0;
  }
#endif
  r = ssb_live_take(a);
  a->led(0);
  return r;
}
#endif
