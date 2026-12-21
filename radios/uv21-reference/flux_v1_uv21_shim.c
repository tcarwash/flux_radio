/* UV-21 U2M (levels 1-3) -> flux_v1_t compatibility shim. SPDX-License-Identifier: MIT */
#include "flux_v1_uv21_shim.h"
#include <stddef.h>

static const flux_uv21_um_api_t *g_um;
static const flux_uv21_shim_ops_t *g_ops;
static uint32_t g_rx_cfg = (1200u | (78u << 16));
static uint16_t g_rx_stash[FLUX_UV21_FSK_WORDS];
static int g_rx_stashed;

void flux_v1_uv21_set_ops(const flux_uv21_shim_ops_t *ops) {
  g_ops = ops;
}

static void u_say(const char *line) {
  if (g_um && g_um->say && line) g_um->say(line);
}
static uint32_t u_ms(void) {
  return (g_um && g_um->ms) ? g_um->ms() : 0u;
}
static void u_delay_us(uint32_t us) {
  if (!g_um || !g_um->delay_us) return;
  for (; us > 100000u; us -= 100000u) g_um->delay_us(100000u);
  g_um->delay_us(us);
}
static int u_cancel_requested(void) { return 0; }
static int u_tune(uint32_t hz, int wide) {
  if (!g_um || !g_um->tune) return FLUX_E_UNSUPPORTED;
  g_um->tune(hz, wide);
  return FLUX_OK;
}
static uint32_t u_rx_hz(void) {
  return (g_um && g_um->rx_hz) ? g_um->rx_hz() : 0u;
}
static int u_rssi_dbm(void) {
  if (!g_um || !g_um->fd_read) return FLUX_E_UNSUPPORTED;
  return (int)((g_um->fd_read(0x67u) & 0x1FFu) >> 1) - 174;
}
static int u_tx_on(uint32_t max_ms) {
  if (g_um && g_um->level >= 3u && g_um->tx_on) {
    int r = g_um->tx_on(max_ms);
    return r == 0 ? FLUX_OK : (r == -2 ? FLUX_E_BUSY : FLUX_E_REFUSED);
  }
  return FLUX_E_UNSUPPORTED;
}
static void u_tx_off(void) {
  if (g_um && g_um->level >= 3u && g_um->tx_off) g_um->tx_off();
}
static int u_tx_pa(int on) { (void)on; return FLUX_E_UNSUPPORTED; }
static int u_key_event(flux_key_event_t *out) { (void)out; return FLUX_E_UNSUPPORTED; }
static int u_key_held(uint8_t key) {
  if (key >= FLUX_KEY_COUNT || key == FLUX_KEY_BAND) return FLUX_E_UNSUPPORTED;
  if (g_um && g_um->level >= 3u && g_um->key_identity)
    return g_um->key_identity() == (int)key ? 1 : 0;
  return FLUX_E_UNSUPPORTED;
}
static int u_disp_info(flux_disp_t *out) {
  if (!out) return FLUX_E_RANGE;
  out->width = (uint16_t)FLUX_UV21_PANEL_W;
  out->height = (uint16_t)FLUX_UV21_PANEL_H;
  out->cols = 21u;
  out->rows = 6u;
  out->bpp = 16u;
  out->flags = 1u; /* color */
  return FLUX_OK;
}
static int u_screen_text(uint8_t row, uint8_t role, const char *s) {
  (void)role;
  if (!g_um || g_um->level < 2u || !g_um->lcd_text) return FLUX_E_UNSUPPORTED;
  g_um->lcd_text(row, s);
  return FLUX_OK;
}
static int u_screen_bar(uint8_t row, uint32_t n, uint32_t d) {
  if (!g_um || g_um->level < 2u || !g_um->lcd_bar) return FLUX_E_UNSUPPORTED;
  g_um->lcd_bar(row, n, d);
  return FLUX_OK;
}
static int u_unsupported_wf(const uint8_t *ring, uint8_t rows, uint8_t head) {
  (void)ring; (void)rows; (void)head; return FLUX_E_UNSUPPORTED;
}
static int u_screen_flush(void) {
  if (g_um && g_um->level >= 2u && g_um->lcd_flush) return g_um->lcd_flush();
  return FLUX_OK;
}
static int u_beep(uint8_t kind) { (void)kind; return FLUX_E_UNSUPPORTED; }
static int u_tone(uint32_t hz, uint32_t ms) { (void)hz; (void)ms; return FLUX_E_UNSUPPORTED; }
static int u_speaker(int on) { (void)on; return FLUX_E_UNSUPPORTED; }
static int u_store_read(uint32_t off, void *buf, uint32_t n) {
  (void)off; (void)buf; (void)n; return FLUX_E_UNSUPPORTED;
}
static int u_store_write(uint32_t off, const void *buf, uint32_t n) {
  (void)off; (void)buf; (void)n; return FLUX_E_UNSUPPORTED;
}
static int u_settings_read(uint8_t *out, uint16_t cap) {
  (void)out; (void)cap; return FLUX_E_UNSUPPORTED;
}
static int u_settings_write(uint16_t key, int32_t value) {
  (void)key; (void)value; return FLUX_E_UNSUPPORTED;
}
static int u_inbox_post(uint8_t kind, const char *from, const char *text) {
  (void)kind; (void)from; (void)text; return FLUX_E_UNSUPPORTED;
}
static int u_notify(uint8_t level, const char *text) {
  (void)level; (void)text; return FLUX_E_UNSUPPORTED;
}
static int u_clock_set(uint32_t utc_ms, uint32_t date, uint32_t w_ms) {
  (void)utc_ms; (void)date; (void)w_ms; return FLUX_E_UNSUPPORTED;
}
static int u_clock_get(uint32_t *utc_ms, uint32_t *date, uint32_t *w_ms) {
  (void)utc_ms; (void)date; (void)w_ms; return FLUX_E_UNSUPPORTED;
}
static int u_stage_packet(uint16_t m, const uint8_t *b, uint16_t l) {
  (void)m; (void)b; (void)l; return FLUX_E_UNSUPPORTED;
}
static int u_poll_result(uint32_t *g, uint32_t *s, int32_t *r) {
  (void)g; (void)s; (void)r; return FLUX_E_UNSUPPORTED;
}
static int u_take_rx(uint8_t *o, uint16_t c, uint16_t *m, unsigned *l) {
  (void)o; (void)c; (void)m; (void)l; return FLUX_E_UNSUPPORTED;
}
static int u_claim_packet(uint16_t m, uint32_t g, uint8_t *o, uint16_t c, unsigned *l) {
  (void)m; (void)g; (void)o; (void)c; (void)l; return FLUX_E_UNSUPPORTED;
}
static int u_complete_packet(uint32_t g, int32_t r) {
  (void)g; (void)r; return FLUX_E_UNSUPPORTED;
}
static int u_publish_rx(uint16_t m, const uint8_t *b, uint16_t l) {
  (void)m; (void)b; (void)l; return FLUX_E_UNSUPPORTED;
}
static int u_mode_info(uint32_t idx, void *out) {
  (void)idx; (void)out; return FLUX_E_UNSUPPORTED;
}
static uint16_t u_fd_read(uint8_t reg) {
  return (g_um && g_um->fd_read) ? g_um->fd_read(reg) : 0u;
}
static int u_fd_write(uint8_t reg, uint16_t value) {
  return (g_um && g_um->fd_write) ? g_um->fd_write(reg, value) : FLUX_E_UNSUPPORTED;
}
static int u_cw_feed(void *st, uint32_t ms, int keyed) {
  (void)st; (void)ms; (void)keyed; return FLUX_E_UNSUPPORTED;
}
static int u_cw_flush(void *st, uint32_t ms) {
  (void)st; (void)ms; return FLUX_E_UNSUPPORTED;
}
static uint16_t u_tone_sample(uint16_t r68, uint16_t r69, uint16_t r6a) {
  (void)r68; (void)r69; (void)r6a; return 0u;
}
static int u_detect_init(void *s, void *m, uint32_t b) {
  (void)s; (void)m; (void)b; return FLUX_E_UNSUPPORTED;
}
static int u_detect_step(void *s) { (void)s; return FLUX_E_UNSUPPORTED; }

static int s_fsk_rx_start(uint32_t baud, uint16_t gain_cfg) {
  if (g_ops && g_ops->fsk_rx_start) return g_ops->fsk_rx_start(baud, gain_cfg);
  if (g_um && g_um->level >= 3u && g_um->fsk_configured) {
    g_rx_stashed = 0;
    g_rx_cfg = (baud & 0xFFFFu) | ((uint32_t)(gain_cfg & 0xFFu) << 16);
    return g_um->fsk_configured(0u, 0, FLUX_UV21_FSK_WORDS, g_rx_cfg);
  }
  return FLUX_E_UNSUPPORTED;
}
static int s_fsk_rx_ready(void) {
  if (g_ops && g_ops->fsk_rx_ready) return g_ops->fsk_rx_ready();
  if (g_um && g_um->level >= 3u && g_um->fsk_configured) {
    if (g_rx_stashed) return 1;
    if (g_um->fsk_configured(1u, g_rx_stash, FLUX_UV21_FSK_WORDS, g_rx_cfg) == (int)FLUX_UV21_FSK_WORDS) {
      g_rx_stashed = 1;
      return 1;
    }
  }
  return 0;
}
static int s_fsk_rx_read(uint16_t *words, uint16_t max_words) {
  if (!words || max_words < FLUX_UV21_FSK_WORDS) return FLUX_E_RANGE;
  if (g_ops && g_ops->fsk_rx_read) return g_ops->fsk_rx_read(words, max_words);
  if (g_um && g_um->level >= 3u && g_um->fsk_configured) {
    if (!g_rx_stashed) {
      int r = g_um->fsk_configured(1u, words, FLUX_UV21_FSK_WORDS, g_rx_cfg);
      return r == (int)FLUX_UV21_FSK_WORDS ? (int)FLUX_UV21_FSK_WORDS : -1;
    }
    for (unsigned i = 0; i < FLUX_UV21_FSK_WORDS; ++i) words[i] = g_rx_stash[i];
    g_rx_stashed = 0;
    return (int)FLUX_UV21_FSK_WORDS;
  }
  return FLUX_E_UNSUPPORTED;
}
static void s_fsk_rx_stop(void) {
  g_rx_stashed = 0;
  if (g_ops && g_ops->fsk_rx_stop) { g_ops->fsk_rx_stop(); return; }
  if (g_um && g_um->level >= 3u && g_um->fsk_configured)
    (void)g_um->fsk_configured(3u, 0, 0u, 0u);
}
static int s_fsk_tx_frame(const uint16_t *words, uint16_t word_count, uint32_t cfg) {
  if (!words || word_count == 0u || word_count > 128u) return FLUX_E_RANGE;
  if (g_ops && g_ops->fsk_tx_frame) return g_ops->fsk_tx_frame(words, word_count, cfg);
  if (g_um && g_um->level >= 3u && g_um->fsk_configured)
    return g_um->fsk_configured(2u, (uint16_t *)(uintptr_t)words, word_count, cfg);
  return FLUX_E_UNSUPPORTED;
}
static int s_card_count(void) {
  if (g_ops && g_ops->card_count) return g_ops->card_count();
  if (g_um && g_um->level >= 3u && g_um->card_count) return g_um->card_count();
  return FLUX_E_UNSUPPORTED;
}
static int s_card_read_slot(unsigned slot, uint8_t *dst, uint32_t cap, uint32_t *out_bytes) {
  if (g_ops && g_ops->card_read_slot) return g_ops->card_read_slot(slot, dst, cap, out_bytes);
  if (g_um && g_um->level >= 3u && g_um->card_read_slot) return g_um->card_read_slot(slot, dst, cap, out_bytes);
  return FLUX_E_UNSUPPORTED;
}
static int s_card_store_record(const uint8_t *record, uint32_t bytes) {
  if (!record || bytes == 0u) return FLUX_E_RANGE;
  if (g_ops && g_ops->card_store_record) return g_ops->card_store_record(record, bytes);
  if (g_um && g_um->level >= 3u && g_um->card_store) return g_um->card_store(record, bytes);
  return FLUX_E_UNSUPPORTED;
}
static int s_rgb565_row(unsigned x, unsigned y, const uint16_t *pixels, unsigned width) {
  if (!pixels || width == 0u) return FLUX_E_RANGE;
  if (x >= FLUX_UV21_PANEL_W || y >= FLUX_UV21_PANEL_H || width > FLUX_UV21_PANEL_W - x)
    return FLUX_E_RANGE;
  if (g_ops && g_ops->panel_window && g_ops->panel_put && g_ops->panel_end) {
    g_ops->panel_window((int)x, (int)y, (int)width, 1);
    g_ops->panel_put(pixels, (int)width);
    g_ops->panel_end();
    return FLUX_OK;
  }
  if (g_um && g_um->level >= 3u && g_um->lcd_rgb565_row)
    return g_um->lcd_rgb565_row(x, y, pixels, width) == 0 ? FLUX_OK : FLUX_E_UNSUPPORTED;
  return FLUX_E_UNSUPPORTED;
}

static int u_fsk_rx_start_stub(uint32_t baud, uint16_t gain_cfg) {
  (void)baud; (void)gain_cfg; return FLUX_E_UNSUPPORTED;
}
static int u_fsk_rx_ready_stub(void) { return 0; }
static int u_fsk_rx_read_stub(uint16_t *words, uint16_t max_words) {
  (void)words; (void)max_words; return FLUX_E_UNSUPPORTED;
}
static void u_fsk_rx_stop_stub(void) {}
static int u_fsk_tx_frame_stub(const uint16_t *words, uint16_t word_count, uint32_t cfg) {
  (void)words; (void)word_count; (void)cfg; return FLUX_E_UNSUPPORTED;
}
static int u_card_count_stub(void) { return FLUX_E_UNSUPPORTED; }
static int u_card_read_slot_stub(unsigned slot, uint8_t *dst, uint32_t cap, uint32_t *out_bytes) {
  (void)slot; (void)dst; (void)cap; (void)out_bytes; return FLUX_E_UNSUPPORTED;
}
static int u_card_store_record_stub(const uint8_t *record, uint32_t bytes) {
  (void)record; (void)bytes; return FLUX_E_UNSUPPORTED;
}

int flux_v1_uv21_rgb565_row(unsigned x, unsigned y, const uint16_t *pixels, unsigned width) {
  return s_rgb565_row(x, y, pixels, width);
}

int flux_v1_from_uv21(const flux_uv21_um_api_t *um, flux_v1_t *out) {
  if (!um || !out) return FLUX_E_RANGE;
  g_um = um;
  g_rx_stashed = 0;
  int has_l3_fsk = (um->level >= 3u && um->fsk_configured != NULL);
  int has_l3_tx = (um->level >= 3u && um->tx_on != NULL && um->tx_off != NULL);
  int has_l3_card = (um->level >= 3u && um->card_store != NULL);
  int has_ops_rx = (g_ops && g_ops->fsk_rx_ready && g_ops->fsk_rx_read && g_ops->fsk_rx_stop);
  int has_ops_tx = (g_ops && g_ops->fsk_tx_frame);
  int has_ops_card = (g_ops && g_ops->card_store_record);

  out->abi = FLUX_ABI;
  out->reserved = 0u;
  out->build_id = 0u;
  out->caps = FLUX_CAP_THEMED_SCREEN | FLUX_CAP_RAW_RF | FLUX_CAP_COLOR_DISPLAY;
  if (um->level >= 3u && um->key_identity) out->caps |= FLUX_CAP_KEY_EVENTS;
  if (has_l3_tx) out->caps |= FLUX_CAP_TX;
  if (has_ops_rx || has_l3_fsk) out->caps |= FLUX_CAP_FSK_RX;
  if (has_ops_tx || (has_l3_fsk && has_l3_tx)) out->caps |= FLUX_CAP_FSK_TX;
  if (has_ops_card || has_l3_card) out->caps |= FLUX_CAP_CARD_STORE;

  out->say = u_say;
  out->ms = u_ms;
  out->delay_us = u_delay_us;
  out->cancel_requested = u_cancel_requested;
  out->tune = u_tune;
  out->rx_hz = u_rx_hz;
  out->rssi_dbm = u_rssi_dbm;
  out->tx_on = u_tx_on;
  out->tx_off = u_tx_off;
  out->tx_pa = u_tx_pa;
  out->key_event = u_key_event;
  out->key_held = u_key_held;
  out->disp_info = u_disp_info;
  out->screen_text = u_screen_text;
  out->screen_bar = u_screen_bar;
  out->screen_wf = u_unsupported_wf;
  out->screen_flush = u_screen_flush;
  out->beep = u_beep;
  out->tone = u_tone;
  out->speaker = u_speaker;
  out->store_read = u_store_read;
  out->store_write = u_store_write;
  out->settings_read = u_settings_read;
  out->settings_write = u_settings_write;
  out->inbox_post = u_inbox_post;
  out->notify = u_notify;
  out->clock_set = u_clock_set;
  out->clock_get = u_clock_get;
  out->stage_packet = u_stage_packet;
  out->poll_result = u_poll_result;
  out->take_rx = u_take_rx;
  out->claim_packet = u_claim_packet;
  out->complete_packet = u_complete_packet;
  out->publish_rx = u_publish_rx;
  out->mode_info = u_mode_info;
  out->fd_read = u_fd_read;
  out->fd_write = u_fd_write;
  out->cw_feed = u_cw_feed;
  out->cw_flush = u_cw_flush;
  out->tone_sample = u_tone_sample;
  out->detect_init = u_detect_init;
  out->detect_step = u_detect_step;

  out->fsk_rx_start = ((g_ops && g_ops->fsk_rx_start) || has_l3_fsk) ? s_fsk_rx_start : u_fsk_rx_start_stub;
  out->fsk_rx_ready = (has_ops_rx || has_l3_fsk) ? s_fsk_rx_ready : u_fsk_rx_ready_stub;
  out->fsk_rx_read = (has_ops_rx || has_l3_fsk) ? s_fsk_rx_read : u_fsk_rx_read_stub;
  out->fsk_rx_stop = (has_ops_rx || has_l3_fsk) ? s_fsk_rx_stop : u_fsk_rx_stop_stub;
  out->fsk_tx_frame = (has_ops_tx || has_l3_fsk) ? s_fsk_tx_frame : u_fsk_tx_frame_stub;
  out->card_count = ((g_ops && g_ops->card_count) || (um->level >= 3u && um->card_count)) ? s_card_count : u_card_count_stub;
  out->card_read_slot = ((g_ops && g_ops->card_read_slot) || (um->level >= 3u && um->card_read_slot)) ? s_card_read_slot : u_card_read_slot_stub;
  out->card_store_record = (has_ops_card || has_l3_card) ? s_card_store_record : u_card_store_record_stub;
  return FLUX_OK;
}
