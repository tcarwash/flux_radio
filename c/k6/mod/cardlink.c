/* CARD LINK: send or receive lossless PixelQSO PXK6 records over FD6818/FD6818B configurable FSK.
   Uses the shared portable CardLink protocol engine (c/common/cardlink_protocol.h). */
#define K6_MODULE_LEVEL 24
#define K6_MODULE_OPT z
#include "../k6_mod.h"
#include "../card_air.h"
#include "../card_record.h"
#include "../../common/flux_mod_v1.h"
#include "k6ui.h"

K6_MODULE_NAME("CARD LINK");

/* The module runtime intentionally has no libgcc division helper. */
uint32_t __aeabi_uidiv(uint32_t numerator, uint32_t denominator) {
  return ui_udiv(numerator, denominator);
}

/* The module linker has no C runtime. Give the included portable codec its own byte helpers. */
static void *cardlink_memcpy(void *dst, const void *src, size_t n) {
  uint8_t *d = (uint8_t *)dst;
  const uint8_t *s = (const uint8_t *)src;
  while (n--) *d++ = *s++;
  return dst;
}
static void *cardlink_memset(void *dst, int value, size_t n) {
  uint8_t *d = (uint8_t *)dst;
  while (n--) *d++ = (uint8_t)value;
  return dst;
}
static int cardlink_memcmp(const void *a, const void *b, size_t n) {
  const uint8_t *x = (const uint8_t *)a, *y = (const uint8_t *)b;
  while (n--) { if (*x != *y) return (int)*x - (int)*y; ++x; ++y; }
  return 0;
}
#define memcpy cardlink_memcpy
#define memset cardlink_memset
#define memcmp cardlink_memcmp
#define K6_MODULE_NO_LIBC 1
#include "../card_air.c"
#include "../card_record.c"
#undef be16
#include "../../common/cardlink_protocol.h"
#undef K6_MODULE_NO_LIBC

#define STORE_BASE 0x190000u
#define STORE_END 0x19A000u
#define STORE_SECTOR 4096u
#define STORE_SLOTS ((STORE_END - STORE_BASE) / STORE_SECTOR)
#define LCD_ROWS 30u
#define LCD_BYTES (16u * LCD_ROWS)

static uint16_t be16_mod(const uint8_t *p) { return (uint16_t)((uint16_t)p[0] << 8 | p[1]); }

static int cardlink_has_rx(const k6_api_t *api) {
  return api && api->level >= 24 && api->fsk_configured && api->fsk_rx_stop;
}

static int cardlink_has_tx(const k6_api_t *api) {
  return api && api->level >= 24 && api->fsk_configured && api->fsk_rx_stop &&
         api->tx_on && api->tx_off;
}

static int cardlink_has_store(const k6_api_t *api) {
  return api && api->level >= 12 && api->card_store;
}

typedef struct {
  const k6_api_t *api;
  ui_t *ui;
  uint8_t *preview;
} k6_cl_ctx_t;

static void show_frequency(ui_t *ui, const k6_api_t *api, const char *mode) {
  char line[UI_COLS + 1], *p;
  p = ui_put(line, mode);
  *p++ = ' ';
  p = ui_mhz(p, api->rx_hz());
  *p = 0;
  ui_text(ui, 1, line);
  ui_now(ui);
}

static void show_preview(const k6_api_t *api, ui_t *ui, const pxk6_card_t *card,
                         uint8_t *preview) {
  char line[UI_COLS + 1];
  unsigned i, n = 0;
  if (!preview || pxk6_card_preview(card, preview, 128, LCD_ROWS) < 0) return;
  ui_text(ui, 0, "PIXELQSO CARD");
  for (i = 0; i < card->callsign_bytes && n < UI_COLS; ++i) line[n++] = (char)card->callsign[i];
  if (card->grid_bytes && n < UI_COLS) line[n++] = ' ';
  for (i = 0; i < card->grid_bytes && n < UI_COLS; ++i) line[n++] = (char)card->grid[i];
  line[n] = 0;
  ui_text(ui, 1, line);
  ui_text(ui, 5, "FULL CARD SAVED");
  api->lcd_wf(preview, LCD_ROWS, 0);
  api->lcd_flush();
}

static uint32_t k6_io_ms(void *c) { return ((k6_cl_ctx_t *)c)->api->ms(); }
static void k6_io_delay(void *c, uint32_t us) { ((k6_cl_ctx_t *)c)->api->delay_us(us); }
static int k6_io_stop(void *c) {
  k6_cl_ctx_t *k = (k6_cl_ctx_t *)c;
  return k->ui->on ? ui_key(k->ui) != 0 : k->api->key_down();
}
static int k6_io_rx_start(void *c, uint32_t cfg) {
  k6_cl_ctx_t *k = (k6_cl_ctx_t *)c;
  return cardlink_has_rx(k->api) ? k->api->fsk_configured(0, 0, 8, cfg) : FLUX_E_UNSUPPORTED;
}
static int k6_io_rx_poll(void *c, uint16_t words[8], uint32_t cfg) {
  return ((k6_cl_ctx_t *)c)->api->fsk_configured(1, words, 8, cfg);
}
static void k6_io_rx_stop(void *c) { ((k6_cl_ctx_t *)c)->api->fsk_rx_stop(); }
static int k6_io_tx_words(void *c, const uint16_t words[8], uint32_t cfg) {
  const k6_api_t *api = ((k6_cl_ctx_t *)c)->api;
  int r = api->tx_on(1800);
  if (r < 0) return r;
  r = api->fsk_configured(2, (uint16_t *)(uintptr_t)words, 8, cfg);
  api->tx_off();
  return r;
}
static int k6_io_store(void *c, const uint8_t *rec, uint32_t bytes) {
  const k6_api_t *api = ((k6_cl_ctx_t *)c)->api;
  return cardlink_has_store(api) ? api->card_store(rec, bytes) : FLUX_E_UNSUPPORTED;
}
static void k6_io_progress(void *c, int sending, uint32_t done, uint32_t total) {
  k6_cl_ctx_t *k = (k6_cl_ctx_t *)c;
  char line[UI_COLS + 1], *p;
  p = ui_put(line, sending ? "DATA " : "RX ");
  p = ui_dec(p, done, 4);
  *p++ = '/';
  p = ui_dec(p, total, 4);
  *p = 0;
  ui_text(k->ui, 2, line);
  ui_flush(k->ui, 250);
}
static void k6_io_status(void *c, const char *line) {
  k6_cl_ctx_t *k = (k6_cl_ctx_t *)c;
  ui_text(k->ui, 2, line);
  ui_now(k->ui);
}
static void k6_io_complete(void *c, const pxk6_card_t *card, const uint8_t *rec, uint32_t n) {
  k6_cl_ctx_t *k = (k6_cl_ctx_t *)c;
  (void)rec;
  (void)n;
  show_preview(k->api, k->ui, card, k->preview);
}

static void init_k6_io(flux_cardlink_io_t *io, k6_cl_ctx_t *kctx) {
  flux_cl_zero(io, sizeof(*io));
  io->ctx = kctx;
  io->ms = k6_io_ms;
  io->delay_us = k6_io_delay;
  io->user_stop = k6_io_stop;
  io->rx_start = k6_io_rx_start;
  io->rx_poll_words = k6_io_rx_poll;
  io->rx_stop = k6_io_rx_stop;
  if (cardlink_has_tx(kctx->api)) io->tx_words = k6_io_tx_words;
  if (cardlink_has_store(kctx->api)) io->card_store = k6_io_store;
  io->on_progress = k6_io_progress;
  io->on_status = k6_io_status;
  io->on_complete = k6_io_complete;
}

static int read_slot(const k6_api_t *api, unsigned slot, uint8_t *record, size_t capacity,
                     size_t *record_bytes, pxk6_card_t *card) {
  uint8_t header[PXK6_HEADER_BYTES];
  size_t bytes;
  uint32_t addr = STORE_BASE + slot * STORE_SECTOR;
  if (slot >= STORE_SLOTS || api->fl_read(addr, header, sizeof header) < 0 ||
      header[0] != 'P' || header[1] != 'X' || header[2] != 'K' || header[3] != '6' || header[4] != 1)
    return FLUX_CL_ERR_NO_CARD;
  bytes = PXK6_HEADER_BYTES + be16_mod(header + 14) + PXK6_CRC_BYTES;
  if (bytes > capacity || bytes > PXK6_MAX_RECORD_BYTES ||
      api->fl_read(addr, record, (uint32_t)bytes) < 0 ||
      pxk6_card_open(record, bytes, card) < 0) return FLUX_CL_ERR_NO_CARD;
  *record_bytes = bytes;
  return 0;
}

static int select_card(const k6_api_t *api, ui_t *ui, uint8_t *record, size_t capacity,
                       size_t *record_bytes, pxk6_card_t *card) {
  uint8_t slots[STORE_SLOTS], header[PXK6_HEADER_BYTES];
  uint8_t preview[LCD_BYTES];
  unsigned n = 0, slot, selected = 0;
  int key;
  char line[UI_COLS + 1], *p;
  if (!ui->on) return FLUX_CL_ERR_UI;
  for (slot = 0; slot < STORE_SLOTS; ++slot) {
    uint32_t addr = STORE_BASE + slot * STORE_SECTOR;
    if (api->fl_read(addr, header, sizeof header) == 0 &&
        header[0] == 'P' && header[1] == 'X' && header[2] == 'K' && header[3] == '6' &&
        header[4] == 1 && be16_mod(header + 14) <= PXK6_MAX_RECORD_BYTES)
      slots[n++] = (uint8_t)slot;
  }
  if (!n) return FLUX_CL_ERR_NO_CARD;
  ui_release(ui);
  for (;;) {
    size_t bytes = 0;
    if (read_slot(api, slots[selected], record, capacity, &bytes, card) < 0) {
      ui_text(ui, 1, "CARD READ ERROR"); ui_now(ui); return FLUX_CL_ERR_NO_CARD;
    }
    p = ui_put(line, "CARD "); p = ui_dec(p, selected + 1, 1); *p++ = '/';
    p = ui_dec(p, n, 1); *p = 0; ui_text(ui, 1, line);
    p = line;
    for (slot = 0; slot < card->callsign_bytes && (size_t)(p - line) < UI_COLS; ++slot)
      *p++ = (char)card->callsign[slot];
    if (card->grid_bytes && (size_t)(p - line) < UI_COLS) *p++ = ' ';
    for (slot = 0; slot < card->grid_bytes && (size_t)(p - line) < UI_COLS; ++slot)
      *p++ = (char)card->grid[slot];
    *p = 0; ui_text(ui, 2, line);
    p = ui_put(line, "ID "); p = ui_dec(p, card->card_id, 4); *p = 0; ui_text(ui, 3, line);
    ui_text(ui, 5, "U/D:PREVIEW 1:SEND X:BACK"); ui_now(ui);
    show_preview(api, ui, card, preview);
    p = ui_put(line, "CARD "); p = ui_dec(p, selected + 1, 1); *p++ = '/';
    p = ui_dec(p, n, 1); *p = 0; ui_text(ui, 1, line); ui_now(ui);
    do {
      key = ui_key(ui);
      if (!key) api->delay_us(10000);
    } while (!key);
    if (key == 'X') return FLUX_CL_ERR_CANCEL;
    if (key == 'U' || key == 'D') {
      if (key == 'U') selected = selected ? selected - 1 : n - 1;
      else selected = selected + 1 >= n ? 0 : selected + 1;
    } else if (key == '1') {
      *record_bytes = bytes;
      return 0;
    }
    api->delay_us(key ? 100000 : 10000);
  }
}

static int run_sender(flux_cardlink_io_t *io, k6_cl_ctx_t *kctx,
                      uint8_t *scratch, size_t scratch_bytes) {
  size_t bytes = 0;
  pxk6_card_t card;
  int r;
  if (!io->tx_words) return FLUX_CL_ERR_TX;
  r = select_card(kctx->api, kctx->ui, scratch, scratch_bytes, &bytes, &card);
  if (r < 0) return r;
  ui_text(kctx->ui, 1, "Start peer RECEIVE");
  ui_text(kctx->ui, 2, "then press # here");
  ui_text(kctx->ui, 5, "#:SEND X:CANCEL"); ui_now(kctx->ui);
  for (;;) {
    int k = ui_key(kctx->ui);
    if (k == 'X') return FLUX_CL_ERR_CANCEL;
    if (k == '#') break;
    kctx->api->delay_us(10000);
  }
  show_frequency(kctx->ui, kctx->api, "SEND");
  r = flux_cardlink_send_record(io, scratch, bytes, &card);
  if (r < 0) return r;
  ui_text(kctx->ui, 1, "TRANSFER COMPLETE");
  ui_text(kctx->ui, 2, "Full color sent");
  ui_now(kctx->ui);
  return 0;
}

static int run_receiver(flux_cardlink_io_t *io, k6_cl_ctx_t *kctx,
                        uint8_t *scratch, size_t scratch_bytes) {
  if (scratch_bytes < PXK6_MAX_RECORD_BYTES + LCD_BYTES) return FLUX_CL_ERR_RAM;
  kctx->preview = scratch + PXK6_MAX_RECORD_BYTES;
  show_frequency(kctx->ui, kctx->api, "RECEIVE");
  ui_text(kctx->ui, 5, "Waiting; X stops"); ui_now(kctx->ui);
  return flux_cardlink_receive_loop(io, scratch, PXK6_MAX_RECORD_BYTES, io->tx_words == 0);
}

int k6_main(const k6_api_t *api) {
  ui_t ui;
  k6_cl_ctx_t kctx;
  flux_cardlink_io_t io;
  uint32_t scratch_bytes = 0;
  uint8_t *scratch;
  int key, result;

  if (!cardlink_has_rx(api) || api->scratch == 0) {
    api->say("CARD LINK needs FSK RX");
    return -1;
  }
  if (!cardlink_has_tx(api)) api->say("TX LOCKED (RX ONLY)");
  if (!cardlink_has_store(api)) api->say("STORE UNAVAILABLE");

  kctx.api = api;
  kctx.ui = &ui;
  kctx.preview = 0;
  init_k6_io(&io, &kctx);

  if (flux_cardlink_probe_fsk(&io) < 0) {
    api->say("NO CONFIG FSK IN FW");
    return -1;
  }
  scratch = (uint8_t *)api->scratch(&scratch_bytes);
  if (!scratch || scratch_bytes < PXK6_MAX_RECORD_BYTES) {
    api->say("CARD LINK needs 2800 B RAM");
    return -2;
  }
  ui_begin(&ui, api, "CARD LINK", "1 BROWSE  2 RECEIVE");
  ui_release(&ui);
  show_frequency(&ui, api, "VHF");
  ui_text(&ui, 5, "1:BROWSE 2:RX X:EXIT"); ui_now(&ui);
  for (;;) {
    key = ui_key(&ui);
    if (key == 'X' || (!ui.on && api->key_down())) return 0;
    if (key == '1') { result = run_sender(&io, &kctx, scratch, scratch_bytes); break; }
    if (key == '2') { result = run_receiver(&io, &kctx, scratch, scratch_bytes); break; }
    api->delay_us(10000);
  }
  api->fsk_rx_stop();
  api->tx_off();
  if (result == FLUX_CL_ERR_CANCEL || result == FLUX_CL_ERR_STOP) ui_end(&ui, "Stopped", 1);
  else if (result == FLUX_CL_ERR_NO_CARD) ui_end(&ui, "No valid card", 0);
  else if (result == FLUX_CL_ERR_TX) ui_end(&ui, "Transfer failed", 0);
  else if (result == FLUX_CL_ERR_RAM) ui_end(&ui, "Need more RAM", 0);
  else if (result == FLUX_CL_ERR_UI) ui_end(&ui, "Use radio screen", 0);
  else ui_end(&ui, result < 0 ? "Transfer failed" : "Done", 0);
  return result;
}
