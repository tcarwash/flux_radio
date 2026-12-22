/* Standalone UV-21 SURF module (U2M ABI 2, API level 2).\n * Interactive spectrum/RSSI surf around rx_hz() with UP/DOWN stepping\
 * and EXIT return. SPDX-License-Identifier: MIT */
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

  for (unsigned tick = 0; tick < 400u; tick++) {
    int k = (api->level >= 2 && api->key_poll) ? api->key_poll() : 0;
    if (k == 0x0d /* EXIT */) break;
    if (k == 0x0e /* UP */) center += 25000u;
    if (k == 0x0f /* DOWN */ && center > 25000u) center -= 25000u;

    uint32_t peak_hz = center;
    int peak2 = -300;
    for (unsigned i = 0; i < 24u; i++) {
      uint32_t f = center - 120000u + i * 10000u;
      api->tune(f, 1);
      api->delay_us(3000u);
      int r2 = um_rssi2(api1);
      if (r2 > peak2) {
        peak2 = r2;
        peak_hz = f;
      }
    }
    api->tune(center, 1);
    int cur2 = um_rssi2(api1);

    if (api->level >= 2 && api->lcd_text && api->lcd_bar && api->lcd_flush) {
      char l0[24], l1[24];
      char *p = um_put(l0, "SURF ");
      p = fmt_mhz(p, center);
      *p++ = ' ';
      um_half_db(p, cur2);
      p = um_put(l1, "PK ");
      p = fmt_mhz(p, peak_hz);
      *p++ = ' ';
      um_half_db(p, peak2);
      api->lcd_text(0, l0);
      api->lcd_text(1, l1);
      int norm = (cur2 + 260) / 2;
      if (norm < 0) norm = 0;
      if (norm > 60) norm = 60;
      api->lcd_bar(2, (uint32_t)norm, 60u);
      
      // Only flush every 3 ticks to reduce flickering
      if (tick % 3 == 0) {
        api->lcd_flush();
      }
    }
    api->delay_us(20000u);
  }

  api->tune(api->rx_hz(), 1);
  api->say("SURF_DONE");
  return 0;
}
