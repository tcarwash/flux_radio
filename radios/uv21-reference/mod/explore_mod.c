/* Standalone UV-21 Explore module (U2M ABI 2, API level 2).
 * Sweeps a 320 kHz window around rx_hz(), tracks peak signal, and
 * renders live progress via U2M UI2 callbacks. SPDX-License-Identifier: MIT */
#include "uv21_mod.h"

typedef struct {
  RADIO_API_PREFIX_FIELDS;
  int (*front_end)(int step);
  void (*lcd_text)(unsigned line, const char *value);
  void (*lcd_bar)(unsigned line, uint32_t done, uint32_t total);
  int (*lcd_flush)(void);
  int (*key_poll)(void);
} um2_api_t;

static char *fmt_mhz(char *p, uint32_t hz) {
  uint32_t mhz = hz / 1000000u;
  uint32_t khz = (hz / 1000u) % 1000u;
  p = um_int(p, (int32_t)mhz);
  *p++ = '.';
  *p++ = (char)('0' + (khz / 100u) % 10u);
  *p++ = (char)('0' + (khz / 10u) % 10u);
  *p++ = (char)('0' + khz % 10u);
  *p = 0;
  return p;
}

int um_main(const um_api_t *api1, uint8_t *ram, uint32_t ram_len) {
  (void)ram;
  (void)ram_len;
  const um2_api_t *api = (const um2_api_t *)api1;
  uint32_t center = api->rx_hz();
  uint32_t peak_hz = center;
  int peak2 = -300;
  const unsigned steps = 32u;

  for (unsigned sweep = 0; sweep < 4u; sweep++) {
    for (unsigned i = 0; i < steps; i++) {
      int k = (api->abi >= 2 && api->level >= 2 && api->key_poll) ? api->key_poll() : 0;
      if (k == 0x0d /* EXIT */) goto done;
      uint32_t f = center - 160000u + i * 10000u;
      api->tune(f, 1);
      api->delay_us(6000u);
      int r2 = um_rssi2(api1);
      if (r2 > peak2) {
        peak2 = r2;
        peak_hz = f;
      }
      if (api->level >= 2 && api->lcd_text && api->lcd_bar && api->lcd_flush && (i & 3u) == 0u) {
        char l0[24], l1[24];
        char *p = um_put(l0, "EXPLORE ");
        fmt_mhz(p, f);
        p = um_put(l1, "PK ");
        p = fmt_mhz(p, peak_hz);
        *p++ = ' ';
        um_half_db(p, peak2);
        api->lcd_text(0, l0);
        api->lcd_text(1, l1);
        api->lcd_bar(2, i + 1u, steps);
        api->lcd_flush();
      }
    }
  }

done:
  api->tune(center, 1);
  char msg[48];
  char *p = um_put(msg, "EX_PEAK ");
  p = fmt_mhz(p, peak_hz);
  p = um_put(p, " ");
  um_half_db(p, peak2);
  api->say(msg);
  return peak2;
}
