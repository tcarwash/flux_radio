/* Experimental UV-21 passive CardLink RX + RGB565 row-blit module (RAM only).
   No TX, no ACK/NAK, no NOR flash writes. SPDX-License-Identifier: MIT */
#include <stdint.h>
#include "../../../c/common/cardlink_rx.h"
#include "../../../c/k6/card_record.h"

typedef struct {
  int (*rx_start)(void);
  int (*rx_ready)(void);
  int (*rx_read)(uint16_t words[8]);
  void (*rx_stop)(void);
  void (*panel_blit_row)(unsigned x, unsigned y, const uint16_t *rgb565, unsigned w);
} uv21_cardlink_ops_t;

int uv21_cardlink_rx_once(const uv21_cardlink_ops_t *ops,
                          flux_cardlink_rx_t *rx,
                          unsigned panel_w,
                          unsigned panel_h) {
  uint16_t words[8];
  uint8_t wire[K6_CA_FRAME_BYTES];
  uint16_t row_buf[128];
  pxk6_card_t card;
  int rc;

  if (!ops || !ops->rx_ready || !ops->rx_read || !rx || panel_w > 128u || panel_h > 160u)
    return -1;
  if (!ops->rx_ready()) return 0;
  if (ops->rx_read(words) < 0) return -2;
  for (unsigned i = 0; i < 8u; ++i) {
    wire[2u * i] = (uint8_t)(words[i] >> 8);
    wire[2u * i + 1u] = (uint8_t)words[i];
  }
  rc = flux_cardlink_rx_feed(rx, wire);
  if (rc != 2) return rc;
  if (pxk6_card_open(rx->buf, rx->total_bytes, &card) < 0) return -3;
  if (ops->panel_blit_row) {
    unsigned draw_h = panel_h < 128u ? panel_h : 128u;
    for (unsigned y = 0; y < draw_h; ++y) {
      if (pxk6_card_render_rgb565_row(&card, y, row_buf, panel_w, draw_h) < 0)
        return -4;
      ops->panel_blit_row(0u, y + 16u, row_buf, panel_w);
    }
  }
  return 2;
}
