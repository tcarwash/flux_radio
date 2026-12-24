/* Standalone UV-21 CARD LINK module (U2M ABI 2, API level 3).
 *
 * Full bidirectional send/receive (plus passive RX fallback) over BK4829
 * configurable FSK using the shared portable CardLink engine
 * (c/common/cardlink_protocol.h), KUL2 PXK6 card slots (IDs 224..233),
 * and full-color 128x112 RGB565 card previews on the ST7735 panel.
 *
 * Position-independent (-fropi): zero writable statics.
 * Optional compile-time automation for headless bench/emulator runs:
 *   -DCARDLINK_AUTO_MODE=1   auto-send card slot CARDLINK_AUTO_SLOT (default 0)
 *   -DCARDLINK_AUTO_MODE=2   auto-enter RECEIVE (passive if CARDLINK_PASSIVE=1)
 * SPDX-License-Identifier: MIT */
#include "uv21_mod.h"
#include "../../../c/common/flux_mod_v1.h"

#ifndef CARDLINK_AUTO_MODE
#define CARDLINK_AUTO_MODE 0
#endif
#ifndef CARDLINK_AUTO_SLOT
#define CARDLINK_AUTO_SLOT 0
#endif
#ifndef CARDLINK_PASSIVE
#define CARDLINK_PASSIVE 0
#endif

typedef struct {
  RADIO_API_PREFIX_FIELDS;
  int (*front_end)(int step);
  /* API 2 */
  void (*lcd_text)(unsigned line, const char *value);
  void (*lcd_bar)(unsigned line, uint32_t done, uint32_t total);
  int (*lcd_flush)(void);
  int (*key_poll)(void);
  /* API 3 */
  int (*key_identity)(void);
  int (*lcd_rgb565_row)(unsigned x, unsigned y, const uint16_t *px, unsigned w);
  int (*tx_on)(uint32_t max_ms);
  void (*tx_off)(void);
  int (*fsk_configured)(uint32_t op, uint16_t *words, uint32_t n, uint32_t cfg);
  int (*card_count)(void);
  int (*card_read_slot)(unsigned slot, uint8_t *dst, uint32_t cap, uint32_t *out_bytes);
  int (*card_store)(const uint8_t *record, uint32_t bytes);
} um3_api_t;

static void *uv_memcpy(void *dst, const void *src, unsigned n) {
  uint8_t *d = (uint8_t *)dst;
  const uint8_t *s = (const uint8_t *)src;
  while (n--) *d++ = *s++;
  return dst;
}
static void *uv_memset(void *dst, int value, unsigned n) {
  uint8_t *d = (uint8_t *)dst;
  while (n--) *d++ = (uint8_t)value;
  return dst;
}
static int uv_memcmp(const void *a, const void *b, unsigned n) {
  const uint8_t *x = (const uint8_t *)a, *y = (const uint8_t *)b;
  while (n--) {
    if (*x != *y) return (int)*x - (int)*y;
    ++x;
    ++y;
  }
  return 0;
}
#define memcpy uv_memcpy
#define memset uv_memset
#define memcmp uv_memcmp
#define K6_MODULE_NO_LIBC 1
#include "../../../c/k6/card_air.c"
#include "../../../c/k6/card_record.c"
#undef be16
#include "../../../c/common/cardlink_protocol.h"
#undef K6_MODULE_NO_LIBC

#define UV_PREVIEW_Y 46u
#define UV_PREVIEW_H 92u
#define UV_PREVIEW_W 128u

typedef struct {
  const um3_api_t *api;
  int last_key;
  uint32_t last_flush_ms;
} uv_cl_ctx_t;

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

static void uv_set_lines(const um3_api_t *api, const char *l0, const char *l1,
                         const char *l2, const char *l5) {
  if (!api || api->level < 2u || !api->lcd_text || !api->lcd_flush) return;
  if (l0) api->lcd_text(0u, l0);
  if (l1) api->lcd_text(1u, l1);
  if (l2) api->lcd_text(2u, l2);
  api->lcd_text(3u, "");
  api->lcd_text(4u, "");
  if (l5) api->lcd_text(5u, l5);
  api->lcd_bar(2u, 0u, 0u);
  api->lcd_flush();
}

static void uv_show_freq(const um3_api_t *api, const char *prefix, uint32_t baud, const char *footer) {
  char line[24];
  char *p = um_put(line, prefix);
  *p++ = ' ';
  p = fmt_mhz(p, api->rx_hz());
  *p++ = ' ';
  um_int(p, (int32_t)baud);
  uv_set_lines(api, "CARD LINK", line, "", footer);
}

/* Edge-triggered key reader over key_identity() so held physical keys do not spin menus. */
static int uv_read_key(uv_cl_ctx_t *u) {
  if (!u || !u->api || u->api->level < 3u || !u->api->key_identity) return -1;
  int k = u->api->key_identity();
  if (k < 0) {
    u->last_key = -1;
    return -1;
  }
  if (k == u->last_key) return -1;
  u->last_key = k;
  return k;
}

static void uv_render_color_card(const um3_api_t *api, const pxk6_card_t *card,
                                 const char *title, const char *footer) {
  char meta[22];
  uint16_t row[UV_PREVIEW_W];
  unsigned i, n = 0;
  for (i = 0; i < card->callsign_bytes && n < 21u; ++i) meta[n++] = (char)card->callsign[i];
  if (card->grid_bytes && n < 21u) meta[n++] = ' ';
  for (i = 0; i < card->grid_bytes && n < 21u; ++i) meta[n++] = (char)card->grid[i];
  meta[n] = 0;
  uv_set_lines(api, title, meta, "", footer);
  if (api->level >= 3u && api->lcd_rgb565_row) {
    for (unsigned y = 0; y < UV_PREVIEW_H; ++y) {
      if (pxk6_card_render_rgb565_row(card, y, row, UV_PREVIEW_W, UV_PREVIEW_H) == 0)
        (void)api->lcd_rgb565_row(0u, UV_PREVIEW_Y + y, row, UV_PREVIEW_W);
    }
  }
}

static uint32_t uv_io_ms(void *c) { return ((uv_cl_ctx_t *)c)->api->ms(); }
static void uv_io_delay(void *c, uint32_t us) { um_wait_us((const um_api_t *)((uv_cl_ctx_t *)c)->api, us); }
static int uv_io_stop(void *c) {
  uv_cl_ctx_t *u = (uv_cl_ctx_t *)c;
  int k = uv_read_key(u);
  return k == FLUX_KEY_EXIT;
}
static int uv_io_rx_start(void *c, uint32_t cfg) {
  const um3_api_t *api = ((uv_cl_ctx_t *)c)->api;
  return (api->level >= 3u && api->fsk_configured) ? api->fsk_configured(0u, 0, FLUX_CL64_WORDS, cfg) : -1;
}
static int uv_io_rx_poll(void *c, uint16_t words[FLUX_CL64_WORDS], uint32_t cfg) {
  return ((uv_cl_ctx_t *)c)->api->fsk_configured(1u, words, FLUX_CL64_WORDS, cfg);
}
static void uv_io_rx_stop(void *c) {
  const um3_api_t *api = ((uv_cl_ctx_t *)c)->api;
  if (api->level >= 3u && api->fsk_configured) (void)api->fsk_configured(3u, 0, 0u, 0u);
}
static int uv_io_tx_words(void *c, const uint16_t words[FLUX_CL64_WORDS], uint32_t cfg) {
  const um3_api_t *api = ((uv_cl_ctx_t *)c)->api;
  int r;
  if (api->level < 3u || !api->tx_on || !api->tx_off || !api->fsk_configured) return -1;
  um_wait_us((const um_api_t *)api, 20000u); /* half-duplex peer TX->RX turnaround */
  r = api->tx_on(1800u);
  if (r < 0) {
    api->say("tx_on err");
    return r;
  }
  r = api->fsk_configured(2u, (uint16_t *)(uintptr_t)words, FLUX_CL64_WORDS, cfg);
  api->tx_off();
  api->say(r == 0 ? "tx ok" : "tx err");
  return r;
}
static int uv_io_store(void *c, const uint8_t *rec, uint32_t bytes) {
  const um3_api_t *api = ((uv_cl_ctx_t *)c)->api;
  return (api->level >= 3u && api->card_store) ? api->card_store(rec, bytes) : -1;
}
static void uv_io_progress(void *c, int sending, uint32_t done, uint32_t total) {
  uv_cl_ctx_t *u = (uv_cl_ctx_t *)c;
  const um3_api_t *api = u->api;
  uint32_t now = api->ms();
  char line[24], *p;
  if (done < total && (uint32_t)(now - u->last_flush_ms) < 250u) return;
  u->last_flush_ms = now;
  p = um_put(line, sending ? "DATA " : "RX ");
  p = um_int(p, (int32_t)done);
  *p++ = '/';
  um_int(p, (int32_t)total);
  if (api->level >= 2u && api->lcd_text && api->lcd_bar && api->lcd_flush) {
    api->lcd_text(2u, line);
    api->lcd_bar(2u, done, total);
    api->lcd_flush();
  }
}
static void uv_io_status(void *c, const char *line) {
  uv_cl_ctx_t *u = (uv_cl_ctx_t *)c;
  u->api->say(line);
  if (u->api->level >= 2u && u->api->lcd_text && u->api->lcd_flush) {
    u->api->lcd_text(2u, line);
    u->api->lcd_flush();
  }
}
static void uv_io_complete(void *c, const pxk6_card_t *card, const uint8_t *rec, uint32_t n) {
  uv_cl_ctx_t *u = (uv_cl_ctx_t *)c;
  (void)rec;
  (void)n;
  u->api->say("CARDLINK RX OK");
  uv_render_color_card(u->api, card, "PIXELQSO CARD", "FULL CARD SAVED");
}

#if CARDLINK_AUTO_MODE != 2
static int uv_browse_and_send(flux_cardlink_io_t *io, uv_cl_ctx_t *u,
                              uint32_t baud, uint8_t *buf, uint32_t cap) {
  const um3_api_t *api = u->api;
  pxk6_card_t card;
  uint32_t bytes = 0;
  int count;
  unsigned sel = (unsigned)CARDLINK_AUTO_SLOT;

  if (!io->tx_words || api->level < 3u || !api->card_count || !api->card_read_slot)
    return FLUX_CL_ERR_TX;
  count = api->card_count();
  if (count <= 0) return FLUX_CL_ERR_NO_CARD;
  if (sel >= (unsigned)count) sel = 0u;

#if CARDLINK_AUTO_MODE == 1
  if (api->card_read_slot(sel, buf, cap, &bytes) != 0 ||
      pxk6_card_open(buf, bytes, &card) != 0)
    return FLUX_CL_ERR_NO_CARD;
#else
  for (;;) {
    char hdr[24], *p;
    if (api->card_read_slot(sel, buf, cap, &bytes) != 0 ||
        pxk6_card_open(buf, bytes, &card) != 0)
      return FLUX_CL_ERR_NO_CARD;
    p = um_put(hdr, "CARD ");
    p = um_int(p, (int32_t)(sel + 1u));
    *p++ = '/';
    um_int(p, count);
    uv_render_color_card(api, &card, hdr, "U/D:PREV 1:SEND X:BK");
    for (;;) {
      int k = uv_read_key(u);
      if (k == FLUX_KEY_EXIT) return FLUX_CL_ERR_CANCEL;
      if (k == FLUX_KEY_UP) { sel = sel ? sel - 1u : (unsigned)count - 1u; break; }
      if (k == FLUX_KEY_DOWN) { sel = sel + 1u >= (unsigned)count ? 0u : sel + 1u; break; }
      if (k == FLUX_KEY_1 || k == FLUX_KEY_MENU) goto confirm_send;
      um_wait_us((const um_api_t *)api, 10000u);
    }
  }
confirm_send:
  uv_set_lines(api, "CARD LINK", "Start peer RECEIVE", "then press # here", "#:SEND X:CANCEL");
  for (;;) {
    int k = uv_read_key(u);
    if (k == FLUX_KEY_EXIT) return FLUX_CL_ERR_CANCEL;
    if (k == FLUX_KEY_POUND) break;
    um_wait_us((const um_api_t *)api, 10000u);
  }
#endif

  uv_show_freq(api, "SEND", baud, "X:CANCEL");
  int r = flux_cl64_send_record(io, FLUX_CARDLINK_CFG(baud), buf, bytes, &card);
  if (r == 0) {
    api->say("TRANSFER COMPLETE");
    uv_set_lines(api, "CARD LINK", "TRANSFER COMPLETE", "Full color sent", "X:EXIT");
  }
  return r;
}
#endif

int um_main(const um_api_t *api1, uint8_t *ram, uint32_t ram_len) {
  const um3_api_t *api = (const um3_api_t *)api1;
  uv_cl_ctx_t uctx;
  flux_cardlink_io_t io;
  int res = 0;

  if (!api || api->level < 3u || !api->fsk_configured) {
    if (api && api->say) api->say("CARD LINK needs API 3");
    return -1;
  }
  if (!ram || ram_len < PXK6_MAX_RECORD_BYTES) {
    api->say("CARD LINK needs 2800 B RAM");
    return -2;
  }

  uctx.api = api;
  uctx.last_key = -1;
  uctx.last_flush_ms = 0u;
  flux_cl_zero(&io, sizeof io);
  io.ctx = &uctx;
  io.ms = uv_io_ms;
  io.delay_us = uv_io_delay;
  io.user_stop = uv_io_stop;
  io.rx_start = uv_io_rx_start;
  io.rx_poll_words = uv_io_rx_poll;
  io.rx_stop = uv_io_rx_stop;
#if !CARDLINK_PASSIVE
  if (api->tx_on && api->tx_off) io.tx_words = uv_io_tx_words;
#endif
  if (api->card_store) io.card_store = uv_io_store;
  io.on_progress = uv_io_progress;
  io.on_status = uv_io_status;
  io.on_complete = uv_io_complete;

  if (flux_cardlink_probe_fsk(&io) < 0) {
    api->say("NO CONFIG FSK IN FW");
    uv_set_lines(api, "CARD LINK", "NO CONFIG FSK IN FW", "Use uv21-slim FSK", "X:EXIT");
    return -1;
  }

  uint32_t baud = FLUX_CARDLINK_BAUD;
#if CARDLINK_AUTO_MODE == 1
  res = uv_browse_and_send(&io, &uctx, baud, ram, ram_len);
#elif CARDLINK_AUTO_MODE == 2
  uv_show_freq(api, "RX", baud, "Waiting; X stops");
  res = flux_cl64_receive_loop(&io, FLUX_CARDLINK_CFG(baud), ram, PXK6_MAX_RECORD_BYTES, CARDLINK_PASSIVE || io.tx_words == 0);
#else
  uv_show_freq(api, "VHF", baud, "1:TX 2:RX 3:SPD X:EX");
  for (;;) {
    int k = uv_read_key(&uctx);
    if (k == FLUX_KEY_EXIT) { res = 0; break; }
    if (k == FLUX_KEY_3) {
      baud = (baud == 1200u) ? 2400u : 1200u;
      uv_show_freq(api, "VHF", baud, "1:TX 2:RX 3:SPD X:EX");
      continue;
    }
    if (k == FLUX_KEY_1) {
      res = uv_browse_and_send(&io, &uctx, baud, ram, ram_len);
      break;
    }
    if (k == FLUX_KEY_2) {
      uv_show_freq(api, "RX", baud, "Waiting; X stops");
      res = flux_cl64_receive_loop(&io, FLUX_CARDLINK_CFG(baud), ram, PXK6_MAX_RECORD_BYTES, io.tx_words == 0);
      break;
    }
    um_wait_us(api1, 10000u);
  }
#endif

  uv_io_rx_stop(&uctx);
  if (api->tx_off) api->tx_off();
  return res;
}
