/* flux_v1_k6_shim.c: presents a K6 k6_api_t (levels 1-32) as a flux_v1_t.
 *
 * Host-side draft (phase 2, first slice). It is not linked into firmware yet.
 * v1 function pointers take no context, so this shim keeps the one k6_api_t
 * in a static: one module runs at a time, so that is safe.
 *
 * Known limit: the K6 key calls report "a key is held" without saying which key,
 * except for virtual keys (2 + N). key_held therefore answers only for virtual
 * keys on API level < 33. From level 33, key_identity also reports physical keys.
 * SPDX-License-Identifier: MIT */
#include "flux_mod_v1.h"
#include "../k6/k6_mod.h"
#include "../k6/user_object_ids.h"

typedef struct {
  int slot;
  int (*lookup)(unsigned id, uint32_t *addr, uint32_t *len);
  int (*read)(uint32_t addr, void *buf, uint32_t n);
  int (*write)(unsigned id, uint32_t off, const void *buf, uint32_t n);
} flux_v1_k6_store_t;

static const flux_v1_k6_store_t *g_store;

void flux_v1_k6_set_store(const flux_v1_k6_store_t *store) {
  g_store = store;
}

static const k6_api_t *g_k6;
static uint32_t g_k6_rx_cfg;
static uint16_t g_k6_rx_stash[8];
static int g_k6_rx_cfg_active;
static int g_k6_rx_stashed;

static void s_say(const char *line) { if (g_k6 && g_k6->say) g_k6->say(line); }
static uint32_t s_ms(void) { return g_k6 ? g_k6->ms() : 0u; }
static void s_delay_us(uint32_t us) { if (g_k6) g_k6->delay_us(us); }
static int s_cancel_requested(void) {
  return (g_k6 && g_k6->level >= 25 && g_k6->cancel_poll) ? (g_k6->cancel_poll() == 1) : 0;
}
static int s_tune(uint32_t hz, int wide) {
  if (!g_k6) return FLUX_E_UNSUPPORTED;
  g_k6->tune(hz, wide);
  return FLUX_OK;
}
static uint32_t s_rx_hz(void) { return g_k6 ? g_k6->rx_hz() : 0u; }
static int s_rssi_dbm(void) {
  if (!g_k6) return FLUX_E_UNSUPPORTED;
  return KM_RSSI_DBM(g_k6->fd_read(0x67));
}
static int s_tx_on(uint32_t max_ms) {
  if (!g_k6 || g_k6->level < 3 || !g_k6->tx_on) return FLUX_E_UNSUPPORTED;
  int r = g_k6->tx_on(max_ms);
  return r == 0 ? FLUX_OK : (r == -2 ? FLUX_E_BUSY : FLUX_E_REFUSED);
}
static void s_tx_off(void) { if (g_k6 && g_k6->level >= 3 && g_k6->tx_off) g_k6->tx_off(); }
static int s_tx_pa(int on) {
  if (!g_k6 || g_k6->level < 3 || !g_k6->tx_pa) return FLUX_E_UNSUPPORTED;
  return g_k6->tx_pa(on);
}

/* Virtual keys only: the K6 reports 2 + N for a cable key, N = k6_live.py KEY_NAMES order.
   v1 key ids 0..20 use the same order, so the mapping is the identity. Physical keys
   report 1 with no identity, so this answers 0 for them. */
static int s_key_held(uint8_t key) {
  if (!g_k6) return FLUX_E_UNSUPPORTED;
  if (key > FLUX_KEY_SIDE2) return FLUX_E_UNSUPPORTED; /* UV-21 SELECT and SIDE3 have no K6 id */
  if (g_k6->level >= 33 && g_k6->key_identity) /* physical + virtual keys */
    return g_k6->key_identity() == (int)key ? 1 : 0;
  if (!g_k6->key_poll) return FLUX_E_UNSUPPORTED;
  int r = g_k6->key_poll();
  return (r >= 2 && r - 2 == (int)key) ? 1 : 0;
}

static int s_disp_info(flux_disp_t *out) {
  if (!out) return FLUX_E_RANGE;
  out->width = 128u; out->height = 64u; out->cols = 21u; out->rows = 6u; out->bpp = 1u; out->flags = 0u;
  return FLUX_OK;
}
static int s_screen_text(uint8_t row, uint8_t role, const char *s) {
  (void)role; /* the K6 has one ink; the theme is applied in firmware */
  if (!g_k6 || g_k6->level < 6 || !g_k6->lcd_text) return FLUX_E_UNSUPPORTED;
  g_k6->lcd_text(row, s);
  return FLUX_OK;
}
static int s_screen_bar(uint8_t row, uint32_t num, uint32_t den) {
  if (!g_k6 || g_k6->level < 6 || !g_k6->lcd_bar) return FLUX_E_UNSUPPORTED;
  g_k6->lcd_bar(row, num, den);
  return FLUX_OK;
}
static int s_screen_wf(const uint8_t *ring, uint8_t rows, uint8_t head) {
  if (!g_k6 || g_k6->level < 6 || !g_k6->lcd_wf) return FLUX_E_UNSUPPORTED;
  g_k6->lcd_wf(ring, rows, head);
  return FLUX_OK;
}
static int s_screen_flush(void) {
  if (!g_k6 || g_k6->level < 6 || !g_k6->lcd_flush) return FLUX_E_UNSUPPORTED;
  return g_k6->lcd_flush();
}
static int s_beep(uint8_t kind) {
  if (!g_k6 || g_k6->level < 22 || !g_k6->action_chirp) return FLUX_E_UNSUPPORTED;
  return g_k6->action_chirp(kind);
}
static int s_clock_set(uint32_t utc_ms, uint32_t date, uint32_t w_ms) {
  if (!g_k6 || g_k6->level < 8 || !g_k6->clock_set) return FLUX_E_UNSUPPORTED;
  return g_k6->clock_set(utc_ms, date, w_ms);
}
static int s_clock_get(uint32_t *utc_ms, uint32_t *date, uint32_t *w_ms) {
  if (!g_k6 || g_k6->level < 8 || !g_k6->clock_get) return FLUX_E_UNSUPPORTED;
  return g_k6->clock_get(utc_ms, date, w_ms) == 0 ? FLUX_OK : FLUX_E_UNSUPPORTED;
}
static int s_settings_read(uint8_t *out, uint16_t cap) {
  if (!g_k6 || g_k6->level < 15 || !g_k6->settings_read) return FLUX_E_UNSUPPORTED;
  return g_k6->settings_read(out, cap);
}
static int s_cw_feed(void *state, uint32_t ms, int keyed) {
  if (!g_k6 || g_k6->level < 17 || !g_k6->cw_feed) return FLUX_E_UNSUPPORTED;
  return g_k6->cw_feed(state, ms, keyed);
}
static int s_cw_flush(void *state, uint32_t ms) {
  if (!g_k6 || g_k6->level < 17 || !g_k6->cw_flush) return FLUX_E_UNSUPPORTED;
  return g_k6->cw_flush(state, ms);
}
static uint16_t s_tone_sample(uint16_t r68, uint16_t r69, uint16_t r6a) {
  if (!g_k6 || g_k6->level < 17 || !g_k6->tone_decode) return 0u;
  return g_k6->tone_decode(r68, r69, r6a);
}
static int s_stage_packet(uint16_t mode_id, const uint8_t *bytes, uint16_t len) {
  if (!g_k6 || g_k6->level < 27 || !g_k6->stage_packet) return FLUX_E_UNSUPPORTED;
  return g_k6->stage_packet(mode_id, bytes, len);
}
static int s_poll_result(uint32_t *generation, uint32_t *state, int32_t *result) {
  if (!g_k6 || g_k6->level < 27 || !g_k6->poll_result) return FLUX_E_UNSUPPORTED;
  return g_k6->poll_result(generation, state, result);
}
static int s_take_rx(uint8_t *out, uint16_t cap, uint16_t *mode_id, unsigned *len) {
  if (!g_k6 || g_k6->level < 27 || !g_k6->take_rx) return FLUX_E_UNSUPPORTED;
  return g_k6->take_rx(out, cap, mode_id, len);
}
static int s_claim_packet(uint16_t mode_id, uint32_t generation, uint8_t *out, uint16_t cap, unsigned *len) {
  if (!g_k6 || g_k6->level < 27 || !g_k6->claim_packet) return FLUX_E_UNSUPPORTED;
  return g_k6->claim_packet(mode_id, generation, out, cap, len);
}
static int s_complete_packet(uint32_t generation, int32_t result) {
  if (!g_k6 || g_k6->level < 27 || !g_k6->complete_packet) return FLUX_E_UNSUPPORTED;
  return g_k6->complete_packet(generation, result);
}
static int s_publish_rx(uint16_t mode_id, const uint8_t *bytes, uint16_t len) {
  if (!g_k6 || g_k6->level < 27 || !g_k6->publish_rx) return FLUX_E_UNSUPPORTED;
  return g_k6->publish_rx(mode_id, bytes, len);
}
static uint16_t s_fd_read(uint8_t reg) { return g_k6 ? g_k6->fd_read(reg) : 0u; }
static int s_fd_write(uint8_t reg, uint16_t value) {
  if (!g_k6) return FLUX_E_UNSUPPORTED;
  return g_k6->fd_write(reg, value);
}

/* Entries the K6 table lacks (or that have no v1 meaning yet) return FLUX_E_UNSUPPORTED.
   One typed stub per signature: no casts between function types. */
static int u_key_event(flux_key_event_t *o) { (void)o; return FLUX_E_UNSUPPORTED; }
static int u_tone(uint32_t hz, uint32_t ms) { (void)hz; (void)ms; return FLUX_E_UNSUPPORTED; }
static int u_speaker(int on) { (void)on; return FLUX_E_UNSUPPORTED; }
static int u_store_read(uint32_t off, void *buf, uint32_t n) {
  uint32_t addr = 0u, cur_len = 0u;
  if (!g_store || !g_store->lookup || !g_store->read) return FLUX_E_UNSUPPORTED;
  if (g_store->slot < 0 || (unsigned)g_store->slot >= KU_OBJECT_MODULE_STORE_COUNT) return FLUX_E_RANGE;
  if (!buf && n) return FLUX_E_RANGE;
  if (off > FLUX_STORE_MAX || n > FLUX_STORE_MAX - off) return FLUX_E_RANGE;
  if (!n) return 0;
  if (g_store->lookup(KU_OBJECT_MODULE_STORE_BASE + (unsigned)g_store->slot, &addr, &cur_len) != 0)
    return 0;
  if (off >= cur_len) return 0;
  uint32_t avail = cur_len - off;
  uint32_t take = n < avail ? n : avail;
  return g_store->read(addr + off, buf, take) == 0 ? (int)take : FLUX_E_REFUSED;
}
static int u_store_write(uint32_t off, const void *buf, uint32_t n) {
  if (!g_store || !g_store->write) return FLUX_E_UNSUPPORTED;
  if (g_store->slot < 0 || (unsigned)g_store->slot >= KU_OBJECT_MODULE_STORE_COUNT) return FLUX_E_RANGE;
  if (!buf && n) return FLUX_E_RANGE;
  if (off > FLUX_STORE_MAX || n > FLUX_STORE_MAX - off) return FLUX_E_RANGE;
  if (!n) return 0;
  return g_store->write(KU_OBJECT_MODULE_STORE_BASE + (unsigned)g_store->slot, off, buf, n);
}
static int u_settings_write(uint16_t key, int32_t value) { (void)key; (void)value; return FLUX_E_UNSUPPORTED; }
static int u_inbox_post(uint8_t kind, const char *from, const char *text) { (void)kind; (void)from; (void)text; return FLUX_E_UNSUPPORTED; }
static int u_notify(uint8_t level, const char *text) { (void)level; (void)text; return FLUX_E_UNSUPPORTED; }
static int u_mode_info(uint32_t index, void *out) { (void)index; (void)out; return FLUX_E_UNSUPPORTED; }
static int u_detect_init(void *scan, void *mem, uint32_t bytes) { (void)scan; (void)mem; (void)bytes; return FLUX_E_UNSUPPORTED; }
static int u_detect_step(void *scan) { (void)scan; return FLUX_E_UNSUPPORTED; }
static int u_fsk_rx_start(uint32_t baud, uint16_t gain_cfg) { (void)baud; (void)gain_cfg; return FLUX_E_UNSUPPORTED; }
static int u_fsk_rx_ready(void) { return 0; }
static int u_fsk_rx_read(uint16_t *words, uint16_t max_words) { (void)words; (void)max_words; return FLUX_E_UNSUPPORTED; }
static void u_fsk_rx_stop(void) {}
static int u_fsk_tx_frame(const uint16_t *words, uint16_t word_count, uint32_t cfg) {
  (void)words; (void)word_count; (void)cfg; return FLUX_E_UNSUPPORTED;
}
static int u_card_count(void) { return FLUX_E_UNSUPPORTED; }
static int u_card_read_slot(unsigned slot, uint8_t *dst, uint32_t cap, uint32_t *out_bytes) {
  (void)slot; (void)dst; (void)cap; (void)out_bytes; return FLUX_E_UNSUPPORTED;
}
static int u_card_store_record(const uint8_t *record, uint32_t bytes) {
  (void)record; (void)bytes; return FLUX_E_UNSUPPORTED;
}

static int s_fsk_rx_start(uint32_t baud, uint16_t gain_cfg) {
  uint32_t cfg = (baud & 0xFFFFu) | ((uint32_t)(gain_cfg & 0xFFu) << 16);
  if (!g_k6 || g_k6->level < 24 || !g_k6->fsk_configured) return FLUX_E_UNSUPPORTED;
  g_k6_rx_stashed = 0;
  g_k6_rx_cfg = cfg;
  int r = g_k6->fsk_configured(0u, 0, 8u, cfg);
  g_k6_rx_cfg_active = (r == 0);
  return r;
}
static int s_fsk_rx_ready(void) {
  if (!g_k6) return 0;
  if (g_k6_rx_cfg_active && g_k6->level >= 24 && g_k6->fsk_configured) {
    if (g_k6_rx_stashed) return 1;
    if (g_k6->fsk_configured(1u, g_k6_rx_stash, 8u, g_k6_rx_cfg) == 8) {
      g_k6_rx_stashed = 1;
      return 1;
    }
    return 0;
  }
  if (g_k6->level < 10 || !g_k6->fsk_rx_ready) return 0;
  return g_k6->fsk_rx_ready();
}
static int s_fsk_rx_read(uint16_t *words, uint16_t max_words) {
  if (!words || max_words < 8u) return FLUX_E_RANGE;
  if (!g_k6) return FLUX_E_UNSUPPORTED;
  if (g_k6_rx_cfg_active && g_k6->level >= 24 && g_k6->fsk_configured) {
    if (!g_k6_rx_stashed) {
      int r = g_k6->fsk_configured(1u, words, 8u, g_k6_rx_cfg);
      return r == 8 ? 8 : -1;
    }
    for (unsigned i = 0; i < 8u; ++i) words[i] = g_k6_rx_stash[i];
    g_k6_rx_stashed = 0;
    return 8;
  }
  if (g_k6->level < 10 || !g_k6->fsk_rx_read) return FLUX_E_UNSUPPORTED;
  return g_k6->fsk_rx_read(words);
}
static void s_fsk_rx_stop(void) {
  g_k6_rx_cfg_active = 0;
  g_k6_rx_stashed = 0;
  if (g_k6 && g_k6->fsk_rx_stop) g_k6->fsk_rx_stop();
}
static int s_fsk_tx_frame(const uint16_t *words, uint16_t word_count, uint32_t cfg) {
  if (!words || word_count == 0u || word_count > 128u) return FLUX_E_RANGE;
  if (!g_k6 || g_k6->level < 24 || !g_k6->fsk_configured) return FLUX_E_UNSUPPORTED;
  return g_k6->fsk_configured(2u, (uint16_t *)(uintptr_t)words, word_count, cfg);
}
#define K6_SHIM_CARD_BASE 0x190000u
#define K6_SHIM_CARD_SECTOR 4096u
#define K6_SHIM_CARD_SLOTS 10u
#define K6_SHIM_CARD_MAX 2800u
static int s_k6_slot_bytes(unsigned hw_slot, uint32_t *out_len) {
  uint8_t h[16];
  if (!g_k6 || g_k6->level < 5 || !g_k6->fl_read || hw_slot >= K6_SHIM_CARD_SLOTS) return -1;
  if (g_k6->fl_read(K6_SHIM_CARD_BASE + hw_slot * K6_SHIM_CARD_SECTOR, h, sizeof h) != 0)
    return -1;
  if (h[0] != 'P' || h[1] != 'X' || h[2] != 'K' || h[3] != '6' || h[4] != 1u) return -1;
  uint32_t total = 16u + (((uint32_t)h[14] << 8) | h[15]) + 4u;
  if (total > K6_SHIM_CARD_MAX) return -1;
  *out_len = total;
  return 0;
}
static int s_card_count(void) {
  if (!g_k6 || g_k6->level < 5 || !g_k6->fl_read) return FLUX_E_UNSUPPORTED;
  int count = 0;
  uint32_t len = 0;
  for (unsigned s = 0; s < K6_SHIM_CARD_SLOTS; ++s)
    if (s_k6_slot_bytes(s, &len) == 0) ++count;
  return count;
}
static int s_card_read_slot(unsigned slot, uint8_t *dst, uint32_t cap, uint32_t *out_bytes) {
  if (!dst || !out_bytes || !cap) return FLUX_E_RANGE;
  if (!g_k6 || g_k6->level < 5 || !g_k6->fl_read) return FLUX_E_UNSUPPORTED;
  unsigned seen = 0;
  uint32_t len = 0;
  for (unsigned s = 0; s < K6_SHIM_CARD_SLOTS; ++s) {
    if (s_k6_slot_bytes(s, &len) != 0) continue;
    if (seen++ != slot) continue;
    if (len > cap) return FLUX_E_RANGE;
    if (g_k6->fl_read(K6_SHIM_CARD_BASE + s * K6_SHIM_CARD_SECTOR, dst, len) != 0)
      return FLUX_E_REFUSED;
    *out_bytes = len;
    return FLUX_OK;
  }
  return FLUX_E_RANGE;
}
static int s_card_store_record(const uint8_t *record, uint32_t bytes) {
  if (!record || bytes == 0u) return FLUX_E_RANGE;
  if (!g_k6 || g_k6->level < 12 || !g_k6->card_store) return FLUX_E_UNSUPPORTED;
  return g_k6->card_store(record, bytes);
}

/* Fill out from a K6 table. Capabilities come from the level the image declares. */
int flux_v1_from_k6(const k6_api_t *k, flux_v1_t *out) {
  if (!k || !out) return FLUX_E_RANGE;
  g_k6 = k;
  g_k6_rx_cfg_active = 0;
  g_k6_rx_stashed = 0;
  out->abi = FLUX_ABI;
  out->reserved = 0u;
  out->build_id = 0u;
  out->caps = 0u;
  if (k->level >= 3) out->caps |= FLUX_CAP_TX;
  if (k->level >= 2) out->caps |= FLUX_CAP_RAW_RF;
  if (k->level >= 6) out->caps |= FLUX_CAP_THEMED_SCREEN;
  if (k->level >= 8) out->caps |= FLUX_CAP_CLOCK;
  if (k->level >= 22) out->caps |= FLUX_CAP_SOUND;
  if (k->level >= 17) out->caps |= FLUX_CAP_DECODE_CW | FLUX_CAP_DECODE_TONE;
  if (k->level >= 27) out->caps |= FLUX_CAP_PACKET_MAILBOX | FLUX_CAP_PACKET_PROVIDER;
  if (k->level >= 26) out->caps |= FLUX_CAP_MODE_REGISTRY;
  if (k->level >= 4) out->caps |= FLUX_CAP_KEY_EVENTS; /* key_held only; no typed events yet */
  if (k->level >= 34 && g_store && g_store->lookup && g_store->read && g_store->write)
    out->caps |= FLUX_CAP_STORE;
  if ((k->level >= 10 && k->fsk_rx_ready && k->fsk_rx_read && k->fsk_rx_stop) ||
      (k->level >= 24 && k->fsk_configured && k->fsk_rx_stop))
    out->caps |= FLUX_CAP_FSK_RX;
  if (k->level >= 24 && k->fsk_configured && k->tx_on && k->tx_off)
    out->caps |= FLUX_CAP_FSK_TX;
  if (k->level >= 12 && k->card_store)
    out->caps |= FLUX_CAP_CARD_STORE;

  out->say = s_say;
  out->ms = s_ms;
  out->delay_us = s_delay_us;
  out->cancel_requested = s_cancel_requested;
  out->tune = s_tune;
  out->rx_hz = s_rx_hz;
  out->rssi_dbm = s_rssi_dbm;
  out->tx_on = s_tx_on;
  out->tx_off = s_tx_off;
  out->tx_pa = s_tx_pa;
  out->key_event = u_key_event; /* typed events: phase 2, step 2a */
  out->key_held = s_key_held;
  out->disp_info = s_disp_info;
  out->screen_text = s_screen_text;
  out->screen_bar = s_screen_bar;
  out->screen_wf = s_screen_wf;
  out->screen_flush = s_screen_flush;
  out->beep = s_beep;
  out->tone = u_tone;
  out->speaker = u_speaker;
  out->store_read = u_store_read;
  out->store_write = u_store_write;
  out->settings_read = s_settings_read;
  out->settings_write = u_settings_write;
  out->inbox_post = u_inbox_post;
  out->notify = u_notify;
  out->clock_set = s_clock_set;
  out->clock_get = s_clock_get;
  out->stage_packet = s_stage_packet;
  out->poll_result = s_poll_result;
  out->take_rx = s_take_rx;
  out->claim_packet = s_claim_packet;
  out->complete_packet = s_complete_packet;
  out->publish_rx = s_publish_rx;
  out->mode_info = u_mode_info;
  out->fd_read = s_fd_read;
  out->fd_write = s_fd_write;
  out->cw_feed = s_cw_feed;
  out->cw_flush = s_cw_flush;
  out->tone_sample = s_tone_sample;
  out->detect_init = u_detect_init;
  out->detect_step = u_detect_step;
  out->fsk_rx_start = (k->level >= 24 && k->fsk_configured) ? s_fsk_rx_start : u_fsk_rx_start;
  out->fsk_rx_ready = ((k->level >= 10 && k->fsk_rx_ready) || (k->level >= 24 && k->fsk_configured)) ? s_fsk_rx_ready : u_fsk_rx_ready;
  out->fsk_rx_read = ((k->level >= 10 && k->fsk_rx_read) || (k->level >= 24 && k->fsk_configured)) ? s_fsk_rx_read : u_fsk_rx_read;
  out->fsk_rx_stop = ((k->level >= 10 || k->level >= 24) && k->fsk_rx_stop) ? s_fsk_rx_stop : u_fsk_rx_stop;
  out->fsk_tx_frame = (k->level >= 24 && k->fsk_configured) ? s_fsk_tx_frame : u_fsk_tx_frame;
  out->card_count = (k->level >= 5 && k->fl_read) ? s_card_count : u_card_count;
  out->card_read_slot = (k->level >= 5 && k->fl_read) ? s_card_read_slot : u_card_read_slot;
  out->card_store_record = (k->level >= 12 && k->card_store) ? s_card_store_record : u_card_store_record;
  return FLUX_OK;
}
