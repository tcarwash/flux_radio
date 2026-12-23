/* SSB (USB) transmit on 446.000 with the radio's own mic: hold PTT, talk at the green light, up to
 * 30 s an over. Any other key leaves. Dummy load only. Lab host with K6_SSB_USER, library slot 29.
 * SPDX-License-Identifier: MIT */
#define SL_PTT 1
#ifndef SL_SECONDS_X10
#define SL_SECONDS_X10 300u
#endif
#define SL_KEEP(a, stats) (void)0
/* UU_FAKE=n: a bench test from the cable, n overs as if PTT were held, then exit. */
#ifdef UU_FAKE
#define RELEASED() 0
#endif
#define k6_main ssb_live_take
#include "ssb_live.c"
#undef k6_main

#ifdef UU_FAKE
#define UU_STUCK() 1
#else
#define UU_STUCK() RELEASED()
#endif

K6_MODULE_NAME("SSB USB");

static void show(const k6_api_t *a, const char *s, const char *u) {
  a->lcd_text(0, "SSB USB 446.000");
  a->lcd_text(1, "Low power, test only");
  a->lcd_text(3, s);
  a->lcd_text(4, u);
  a->lcd_flush();
}

int k6_main(const k6_api_t *a) {
  unsigned down = 0, overs = 0;
  int r;
  char code[12];
  if (a->level < 7) return -3;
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
    show(a, "Wait for green", "");
    r = ssb_live_take(a);
    a->led(0);
    *hex(code, (uint32_t)r, 8) = 0;
    /* -7: PTT let go. 96: the 30 s ran out. */
    a->say(code);
    show(a, r == -7 || r == 96 ? "Hold PTT to talk" : r == -1 ? "Refused or busy" : "Did not send",
         r == -7 || r == 96 ? "Other key: exit" : code);
    while (!UU_STUCK() && !km_power_switch_off()) a->delay_us(1000);
    a->delay_us(100000);
  }
  /* The radio's own PTT would transmit plain FM: never return with it held. */
  while (!UU_STUCK() && !km_power_switch_off()) a->delay_us(1000);
  return 96;
}
