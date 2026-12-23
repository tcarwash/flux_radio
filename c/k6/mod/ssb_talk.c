/* Built-in microphone test of ssb_live.c, with the cable out. Dummy load only, lab host only.
 *
 * Start it over the cable, then pull the cable from the radio. Hold PTT, talk when the green
 * light comes on: the press is one transmission of SL_SECONDS_X10 at most, and letting go ends it.
 * After TK_TAKES presses, TK_WAIT ms or any key it repeats its numbers for a minute (or until a key). SPDX-License-Identifier: MIT */
#define SL_PTT 1
/* The cable is out while it talks, so the numbers wait at the end of the scratch RAM. */
#define SL_KEEP(a, stats) keep(a, stats)
#include "../k6_mod.h"
typedef struct { uint32_t n, take[3][5]; } kept_t;
static kept_t *kept(const k6_api_t *a) {
  uint32_t bytes = 0;
  uint8_t *s = a->scratch(&bytes);
  return (kept_t *)(void *)(s + ((bytes - sizeof(kept_t)) & ~3u));
}
static void keep(const k6_api_t *a, const uint32_t *stats) {
  kept_t *k = kept(a);
  unsigned i;
  for (i = 0; i < 4; i++) k->take[k->n][i] = stats[i];
}
/* TK_FAKE: a rehearsal from the cable, as if PTT were pressed. */
#ifdef TK_FAKE
#define RELEASED() 0
#endif
#define k6_main ssb_live_take
#include "ssb_live.c"
#undef k6_main
#ifndef TK_TAKES
#define TK_TAKES 1u    /* the lab host allows one transmission per start */
#endif
#ifndef TK_WAIT
#define TK_WAIT 120000u
#endif
#ifndef TK_REPORT
#define TK_REPORT 60000u
#endif
/* TK_DRY: everything but the transmission. */

/* PTT held (want 1) or let go (want 0) for ms without a break: 0, or -1 on a key or the time limit. */
static int ptt_for(const k6_api_t *a, int want, unsigned ms, uint32_t t0) {
  unsigned n = 0;
#ifdef TK_FAKE
  a->delay_us(ms * 1000u);
  return 0;
#endif
  while (n < ms) {
    if (km_power_switch_off() || a->key_down() || a->ms() - t0 > TK_WAIT) return -1;
    a->delay_us(1000);
    n = RELEASED() == !want ? n + 1 : 0;
  }
  return 0;
}

static void show(const k6_api_t *a, const char *s, const char *u) {
  a->lcd_text(0, "SSB MIC TEST");
  a->lcd_text(1, "Dummy load. Cable out");
  a->lcd_text(3, s);
  a->lcd_text(4, u);
  a->lcd_flush();
}

int k6_main(const k6_api_t *a) {
  uint32_t t0 = a->ms();
  unsigned take;
  int r = 0;
  char left[] = "Takes left: 0", code[12];
  uint32_t bytes = 0;
  kept_t *k;
  (void)a->scratch(&bytes);
  if (a->level < 7) return -3;
  if (bytes < sizeof(live_t) + sizeof(kept_t) + 4) return -2;
  k = kept(a);
  for (take = 0; take < sizeof *k / 4; take++) ((uint32_t *)k)[take] = 0;
  for (take = 0; take < TK_TAKES; take++) {
    left[12] = (char)('0' + TK_TAKES - take);
    show(a, "Hold PTT, then talk", left);
    /* Pulling the plug can rub the line low: ask for a quiet second, then a firm press. */
    if (ptt_for(a, 0, 1000, t0) || ptt_for(a, 1, 150, t0)) break;
#ifdef TK_DRY
    a->led(1), a->delay_us(500000), a->led(0), r = 96;
#else
    r = ssb_live_take(a);
#endif
    a->led(0);
    *hex(code, (uint32_t)r, 8) = 0;
    k->take[take][4] = (uint32_t)r;
    k->n = take + 1;
    show(a, r == 96 ? "Done, let go of PTT" : r == -7 ? "Stopped early" : "Did not work", code);
  }
  show(a, "Finished", "Plug the cable in");
  a->delay_us(1000000);
  for (t0 = a->ms(); a->ms() - t0 < TK_REPORT && !a->key_down() && !km_power_switch_off();) {
    unsigned i, j;
    char line[61], *p;
    for (i = 0; i < k->n; i++) {
      for (p = line, j = 0; j < 5; j++) p = hex(p, k->take[i][j], 8);
      *p = 0;
      a->say(line);
    }
    a->delay_us(1000000);
  }
  /* The radio's own PTT would transmit plain FM: never return with it held. */
#ifndef TK_FAKE
  while (!RELEASED() && !km_power_switch_off()) a->delay_us(1000);
#endif
  a->delay_us(300000);
  return k->n ? 96 : -7;
}
