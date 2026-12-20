#include <assert.h>
#include <stdint.h>
#include <string.h>
#include "radios/uv21-reference/flux_v1_uv21_shim.h"

static int g_win_calls = 0;
static int g_put_calls = 0;
static int g_end_calls = 0;
static int g_last_x = -1, g_last_y = -1, g_last_w = -1, g_last_h = -1;
static uint16_t g_last_px[128];
static int g_last_n = 0;

static void fake_panel_window(int x, int y, int w, int h) {
  g_win_calls++;
  g_last_x = x; g_last_y = y; g_last_w = w; g_last_h = h;
}
static void fake_panel_put(const uint16_t *px, int n) {
  g_put_calls++;
  g_last_n = n;
  if (n > 0 && n <= 128) memcpy(g_last_px, px, (size_t)n * sizeof(uint16_t));
}
static void fake_panel_end(void) { g_end_calls++; }

static int fake_rx_ready(void) { return 1; }
static int fake_rx_read(uint16_t *words, uint16_t max_words) {
  if (max_words < 8u) return -1;
  for (unsigned i = 0; i < 8u; ++i) words[i] = (uint16_t)(0x1000u + i);
  return 8;
}
static void fake_rx_stop(void) {}

int main(void) {
  flux_uv21_um_api_t um;
  flux_v1_t v;
  memset(&um, 0, sizeof um);
  um.abi = 2u;
  um.level = 1u;

  /* Without ops: fail closed on FSK RX/TX and RGB565 row blit. */
  flux_v1_uv21_set_ops(NULL);
  assert(flux_v1_from_uv21(&um, &v) == FLUX_OK);
  assert(!flux_has(&v, FLUX_CAP_FSK_RX));
  assert(!flux_has(&v, FLUX_CAP_FSK_TX));
  assert(!flux_has(&v, FLUX_CAP_RGB565_ROW));
  assert(v.rgb565_row(0, 0, g_last_px, 4u) == FLUX_E_UNSUPPORTED);
  assert(v.fsk_rx_read(g_last_px, 8u) == FLUX_E_UNSUPPORTED);

  /* With panel + FSK RX ops: maps rgb565_row -> panel_window/panel_put/panel_end. */
  flux_uv21_shim_ops_t ops;
  memset(&ops, 0, sizeof ops);
  ops.fsk_rx_ready = fake_rx_ready;
  ops.fsk_rx_read = fake_rx_read;
  ops.fsk_rx_stop = fake_rx_stop;
  ops.panel_window = fake_panel_window;
  ops.panel_put = fake_panel_put;
  ops.panel_end = fake_panel_end;

  flux_v1_uv21_set_ops(&ops);
  assert(flux_v1_from_uv21(&um, &v) == FLUX_OK);
  assert(flux_has(&v, FLUX_CAP_FSK_RX));
  assert(!flux_has(&v, FLUX_CAP_FSK_TX));
  assert(flux_has(&v, FLUX_CAP_RGB565_ROW));

  uint16_t words[8] = {0};
  assert(v.fsk_rx_read(words, 8u) == 8);
  assert(words[0] == 0x1000u && words[7] == 0x1007u);
  assert(v.fsk_rx_read(words, 4u) == FLUX_E_RANGE);

  uint16_t row[4] = { 0xF800u, 0x07E0u, 0x001Fu, 0xFFFFu };
  assert(v.rgb565_row(0u, 16u, row, 4u) == FLUX_OK);
  assert(g_win_calls == 1 && g_put_calls == 1 && g_end_calls == 1);
  assert(g_last_x == 0 && g_last_y == 16 && g_last_w == 4 && g_last_h == 1 && g_last_n == 4);
  assert(memcmp(g_last_px, row, sizeof row) == 0);
  assert(v.rgb565_row(126u, 0u, row, 4u) == FLUX_E_RANGE);

  flux_v1_uv21_set_ops(NULL);
  return 0;
}
