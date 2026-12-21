/* UV-21 U2M -> flux_v1_t compatibility shim. SPDX-License-Identifier: MIT */
#ifndef FLUX_V1_UV21_SHIM_H
#define FLUX_V1_UV21_SHIM_H
#include <stdint.h>
#include "../../c/common/flux_mod_v1.h"

#define FLUX_UV21_PANEL_W 128u
#define FLUX_UV21_PANEL_H 160u
#define FLUX_UV21_FSK_WORDS 8u

typedef struct {
  uint16_t abi;
  uint16_t level;
  void (*say)(const char *s);
  uint32_t (*ticks)(void);
  uint16_t (*fd_read)(uint8_t reg);
  int (*fd_write)(uint8_t reg, uint16_t value);
  void (*delay_us)(uint32_t us);
  void (*tune)(uint32_t hz, int wide);
  uint32_t (*rx_hz)(void);
  uint32_t (*ms)(void);
  int (*front_end)(int step);
  /* API 2 (optional when level >= 2) */
  void (*lcd_text)(unsigned line, const char *value);
  void (*lcd_bar)(unsigned line, uint32_t done, uint32_t total);
  int (*lcd_flush)(void);
  int (*key_poll)(void);
  /* API 3 (optional when level >= 3) */
  int (*key_identity)(void);
  int (*lcd_rgb565_row)(unsigned x, unsigned y, const uint16_t *px, unsigned w);
  int (*tx_on)(uint32_t max_ms);
  void (*tx_off)(void);
  int (*fsk_configured)(uint32_t op, uint16_t *words, uint32_t n, uint32_t cfg);
  int (*card_count)(void);
  int (*card_read_slot)(unsigned slot, uint8_t *dst, uint32_t cap, uint32_t *out_bytes);
  int (*card_store)(const uint8_t *record, uint32_t bytes);
} flux_uv21_um_api_t;

typedef struct {
  /* Optional raw FSK RX hooks (FD6818B/BK4829). */
  int (*fsk_rx_start)(uint32_t baud, uint16_t gain_cfg);
  int (*fsk_rx_ready)(void);
  int (*fsk_rx_read)(uint16_t *words, uint16_t max_words);
  void (*fsk_rx_stop)(void);

  /* Optional guarded FSK TX hook. */
  int (*fsk_tx_frame)(const uint16_t *words, uint16_t word_count, uint32_t cfg);

  /* ST7735S RGB565 panel primitives (write-only). */
  void (*panel_window)(int x, int y, int w, int h);
  void (*panel_put)(const uint16_t *px, int n);
  void (*panel_end)(void);

  /* Optional card store hooks. */
  int (*card_count)(void);
  int (*card_read_slot)(unsigned slot, uint8_t *dst, uint32_t cap, uint32_t *out_bytes);
  int (*card_store_record)(const uint8_t *record, uint32_t bytes);
} flux_uv21_shim_ops_t;

void flux_v1_uv21_set_ops(const flux_uv21_shim_ops_t *ops);
int flux_v1_from_uv21(const flux_uv21_um_api_t *um, flux_v1_t *out);
int flux_v1_uv21_rgb565_row(unsigned x, unsigned y, const uint16_t *pixels, unsigned width);
#endif
