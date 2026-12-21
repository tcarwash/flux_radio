/* End-to-end host test for the shared CardLink protocol over flux_v1_t shims
 * across K6/Orange (flux_v1_from_k6) and UV-21 Level 3 (flux_v1_from_uv21).
 *
 * Verifies:
 *  1. Startup FSK probe fails closed on stub firmware (K6 4-pack / uv21-generic).
 *  2. Bidirectional stop-and-wait transfer K6 -> UV-21 with FIFO byte-swap
 *     tolerance, simulated lost ACK (duplicate DATA re-ACK), card_store, and
 *     RGB565 row rendering.
 *  3. Reverse bidirectional transfer UV-21 -> K6 reading back from UV-21's
 *     card_count/card_read_slot and storing into K6's card_store.
 * SPDX-License-Identifier: MIT */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "c/common/flux_mod_v1.h"
#include "c/k6/k6_mod.h"
#include "c/k6/card_air.h"
#include "c/k6/card_record.h"
#include "c/common/cardlink_protocol.h"
#include "radios/uv21-reference/flux_v1_uv21_shim.h"

int flux_v1_from_k6(const k6_api_t *k, flux_v1_t *out);

static uint32_t g_now_ms = 100u;
static uint32_t fake_ms(void) { g_now_ms += 1u; return g_now_ms; }
static void fake_delay(uint32_t us) { (void)us; g_now_ms += 1u; }
static uint16_t fake_fd_read(uint8_t r) { (void)r; return 0x4829u; }
static int fake_fd_write(uint8_t r, uint16_t v) { (void)r; (void)v; return 0; }

/* Simulated half-duplex air FIFO between Peer A (K6) and Peer B (UV-21). */
static uint16_t g_air_words[8];
static int g_air_valid = 0;
static int g_air_sender = 0; /* 1=K6, 2=UV21 */
static int g_swap_on_uv21_rx = 1;
static int g_drop_next_uv21_ack = 0;

/* K6 simulated flash & card store (0x190000..0x19A000). */
static uint8_t g_k6_flash[10 * 4096];
static int g_k6_tx_on = 0;
static int g_k6_rx_on = 0;
static int g_k6_stub_fsk = 0;

static int k6_fl_read(uint32_t addr, void *buf, uint32_t n) {
  if (addr < 0x190000u || addr + n > 0x190000u + sizeof(g_k6_flash)) return -1;
  memcpy(buf, g_k6_flash + (addr - 0x190000u), n);
  return 0;
}
static int k6_card_store(const uint8_t *rec, uint32_t n) {
  if (n > 2800u) return -1;
  memcpy(g_k6_flash + 4096u, rec, n); /* store into slot 1 */
  return 1;
}
static int k6_tx_on(uint32_t max_ms) { (void)max_ms; g_k6_tx_on = 1; return 0; }
static void k6_tx_off(void) { g_k6_tx_on = 0; }
static void k6_fsk_rx_stop(void) { g_k6_rx_on = 0; }

static void drive_responder_step(void);

static int k6_fsk_configured(uint32_t op, uint16_t *words, uint32_t n, uint32_t cfg) {
  (void)cfg;
  if (g_k6_stub_fsk) return -1;
  if (op == 0u) { g_k6_rx_on = 1; return 0; }
  if (op == 1u) {
    if (!g_k6_rx_on || n != 8u) return -1;
    if (!g_air_valid || g_air_sender == 1) return 0;
    memcpy(words, g_air_words, 16u);
    g_air_valid = 0;
    return 8;
  }
  if (op == 2u) {
    if (!g_k6_tx_on || n != 8u) return -1;
    memcpy(g_air_words, words, 16u);
    g_air_valid = 1;
    g_air_sender = 1;
    drive_responder_step();
    return 0;
  }
  return -1;
}

/* UV-21 Level 3 simulated state */
static uint8_t g_uv_card[2800];
static uint32_t g_uv_card_len = 0;
static int g_uv_tx_on = 0;
static int g_uv_rx_on = 0;
static int g_uv_stub_fsk = 0;
static uint16_t g_uv_panel[92][128];
static int g_uv_panel_rows = 0;

static int uv_tx_on(uint32_t max_ms) { (void)max_ms; g_uv_tx_on = 1; return 0; }
static void uv_tx_off(void) { g_uv_tx_on = 0; }
static int uv_rgb565_row(unsigned x, unsigned y, const uint16_t *px, unsigned w) {
  if (x != 0u || w != 128u || y >= 92u) return -1;
  memcpy(g_uv_panel[y], px, 128u * sizeof(uint16_t));
  g_uv_panel_rows++;
  return 0;
}
static int uv_card_count(void) { return g_uv_card_len ? 1 : 0; }
static int uv_card_read_slot(unsigned slot, uint8_t *dst, uint32_t cap, uint32_t *out_bytes) {
  if (slot != 0u || !g_uv_card_len || g_uv_card_len > cap) return -1;
  memcpy(dst, g_uv_card, g_uv_card_len);
  *out_bytes = g_uv_card_len;
  return 0;
}
static int uv_card_store(const uint8_t *rec, uint32_t bytes) {
  if (bytes > sizeof(g_uv_card)) return -1;
  memcpy(g_uv_card, rec, bytes);
  g_uv_card_len = bytes;
  return 0;
}
static int uv_fsk_configured(uint32_t op, uint16_t *words, uint32_t n, uint32_t cfg) {
  (void)cfg;
  if (g_uv_stub_fsk) return -1;
  if (op == 3u) { g_uv_rx_on = 0; return 0; }
  if (op == 0u) { g_uv_rx_on = 1; return 0; }
  if (op == 1u) {
    if (!g_uv_rx_on || n != 8u) return -1;
    if (!g_air_valid || g_air_sender == 2) return 0;
    for (unsigned i = 0; i < 8u; ++i) {
      uint16_t w = g_air_words[i];
      words[i] = g_swap_on_uv21_rx ? (uint16_t)((w << 8) | (w >> 8)) : w;
    }
    g_air_valid = 0;
    return 8;
  }
  if (op == 2u) {
    if (!g_uv_tx_on || n != 8u) return -1;
    if (g_drop_next_uv21_ack) {
      g_drop_next_uv21_ack = 0;
      g_air_valid = 0;
      return 0;
    }
    memcpy(g_air_words, words, 16u);
    g_air_valid = 1;
    g_air_sender = 2;
    drive_responder_step();
    return 0;
  }
  return -1;
}

/* Single-thread cooperative responder state so send_record's stop-and-wait
   loop talks to an actual flux_v1 peer receiver state machine! */
static int g_responder_target = 0; /* 2=UV21 responder, 1=K6 responder */
static flux_v1_t g_v1_k6, g_v1_uv;
static uint8_t g_rx_scratch[PXK6_MAX_RECORD_BYTES];
static size_t g_rx_len = 0, g_rx_got = 0;
static uint32_t g_rx_crc = 0;
static uint16_t g_rx_tid = 0, g_rx_seq = 0;
static int g_rx_active = 0, g_rx_done = 0;

static void responder_reset(int target) {
  g_responder_target = target;
  memset(g_rx_scratch, 0, sizeof g_rx_scratch);
  g_rx_len = g_rx_got = 0;
  g_rx_crc = 0;
  g_rx_tid = g_rx_seq = 0;
  g_rx_active = g_rx_done = 0;
}

/* Exercises the responder's flux_v1_t FSK RX + ACK/NAK TX + card_store_record! */
static void drive_responder_step(void) {
  if (!g_air_valid || !g_responder_target || g_air_sender == g_responder_target) return;
  const flux_v1_t *rx_api = (g_responder_target == 2) ? &g_v1_uv : &g_v1_k6;
  uint16_t words[8];
  uint8_t wire[K6_CA_FRAME_BYTES];
  k6_card_air_frame_t f;

  assert(rx_api->fsk_rx_start(1200u, 78u) == 0);
  assert(rx_api->fsk_rx_ready() == 1);
  assert(rx_api->fsk_rx_read(words, 8u) == 8);
  rx_api->fsk_rx_stop();
  assert(flux_cardlink_words_to_wire(words, wire) == 0);
  assert(k6_card_air_decode(wire, &f) == 0);

  uint8_t reply_kind = 0;
  if (f.kind == K6_CA_BEGIN && f.sequence == 0u) {
    assert(flux_cardlink_parse_meta(f.payload, &g_rx_len, &g_rx_crc));
    g_rx_tid = f.transfer_id;
    g_rx_got = 0;
    g_rx_seq = 1u;
    g_rx_active = 1;
    g_rx_done = 0;
    reply_kind = K6_CA_ACK;
  } else if (g_rx_active && f.transfer_id == g_rx_tid && f.kind == K6_CA_DATA) {
    if (f.sequence < g_rx_seq && f.sequence > 0u) {
      /* Duplicate DATA after a dropped ACK: re-ACK! */
      reply_kind = K6_CA_ACK;
    } else if (f.sequence == g_rx_seq) {
      size_t take = g_rx_len - g_rx_got;
      if (take > K6_CA_PAYLOAD_BYTES) take = K6_CA_PAYLOAD_BYTES;
      memcpy(g_rx_scratch + g_rx_got, f.payload, take);
      g_rx_got += take;
      g_rx_seq++;
      reply_kind = K6_CA_ACK;
    }
  } else if (g_rx_active && f.transfer_id == g_rx_tid && f.kind == K6_CA_END &&
             f.sequence == g_rx_seq && g_rx_got == g_rx_len) {
    assert(pxk6_crc32(g_rx_scratch, g_rx_len) == g_rx_crc);
    pxk6_card_t card;
    assert(pxk6_card_open(g_rx_scratch, g_rx_len, &card) == 0);
    assert(rx_api->card_store_record(g_rx_scratch, (uint32_t)g_rx_len) >= 0);
    if (g_responder_target == 2) {
      uint16_t row[128];
      for (unsigned y = 0; y < 92u; ++y) {
        assert(pxk6_card_render_rgb565_row(&card, y, row, 128u, 92u) == 0);
        assert(flux_v1_uv21_rgb565_row(0u, y, row, 128u) == FLUX_OK);
      }
    }
    g_rx_seq++;
    g_rx_done = 1;
    reply_kind = K6_CA_ACK;
  }

  if (reply_kind) {
    k6_card_air_frame_t ack;
    uint8_t raw_ack[K6_CA_FRAME_BYTES];
    uint16_t ack_words[8];
    memset(&ack, 0, sizeof ack);
    ack.kind = reply_kind;
    ack.transfer_id = g_rx_tid;
    ack.sequence = g_rx_seq;
    assert(k6_card_air_encode(&ack, raw_ack) == 0);
    flux_cardlink_raw_to_words(raw_ack, ack_words);
    /* Prevent infinite ping-pong: reply goes into air buffer without recursing. */
    int saved_target = g_responder_target;
    g_responder_target = 0;
    assert(rx_api->tx_on(1800u) == FLUX_OK);
    assert(rx_api->fsk_tx_frame(ack_words, 8u, FLUX_CARDLINK_FSK_CFG) == 0);
    rx_api->tx_off();
    g_responder_target = saved_target;
  }
}

static size_t make_test_pxk6(uint8_t *rec) {
  /* 2x2 PXK6 card: AG7SU CN85, green (0,15,0) & blue (0,0,15) */
  size_t total = 16u + 5u + 4u + 6u + 1u + 4u;
  memset(rec, 0, total);
  memcpy(rec, "PXK6", 4);
  rec[4] = 1;
  rec[6] = 0x04; rec[7] = 0xD2; /* card_id = 1234 */
  rec[8] = 2; rec[9] = 2;
  rec[10] = 2; rec[11] = 1;
  rec[12] = 5; rec[13] = 4;
  uint16_t payload = 5 + 4 + 6 + 1;
  rec[14] = (uint8_t)(payload >> 8);
  rec[15] = (uint8_t)(payload & 0xFFu);
  memcpy(rec + 16, "AG7SUCN85", 9);
  rec[26] = 15; /* palette[0] green */
  rec[30] = 15; /* palette[1] blue */
  rec[31] = 0x50;
  uint32_t crc = pxk6_crc32(rec, total - 4u);
  rec[total - 4u] = (uint8_t)(crc >> 24);
  rec[total - 3u] = (uint8_t)(crc >> 16);
  rec[total - 2u] = (uint8_t)(crc >> 8);
  rec[total - 1u] = (uint8_t)(crc & 0xFFu);
  return total;
}

int main(void) {
  k6_api_t k6;
  flux_uv21_um_api_t uv;
  memset(&k6, 0, sizeof k6);
  memset(&uv, 0, sizeof uv);
  memset(g_k6_flash, 0xFF, sizeof g_k6_flash);

  uint8_t card_bytes[64];
  size_t card_len = make_test_pxk6(card_bytes);
  memcpy(g_k6_flash, card_bytes, card_len); /* K6 slot 0 */

  k6.abi = KM_ABI;
  k6.level = 33;
  k6.ms = fake_ms;
  k6.delay_us = fake_delay;
  k6.fd_read = fake_fd_read;
  k6.fd_write = fake_fd_write;
  k6.tx_on = k6_tx_on;
  k6.tx_off = k6_tx_off;
  k6.fl_read = k6_fl_read;
  k6.fsk_rx_stop = k6_fsk_rx_stop;
  k6.fsk_configured = k6_fsk_configured;
  k6.card_store = k6_card_store;

  uv.abi = 2u;
  uv.level = 3u;
  uv.ms = fake_ms;
  uv.delay_us = fake_delay;
  uv.fd_read = fake_fd_read;
  uv.fd_write = fake_fd_write;
  uv.lcd_rgb565_row = uv_rgb565_row;
  uv.tx_on = uv_tx_on;
  uv.tx_off = uv_tx_off;
  uv.fsk_configured = uv_fsk_configured;
  uv.card_count = uv_card_count;
  uv.card_read_slot = uv_card_read_slot;
  uv.card_store = uv_card_store;

  flux_v1_uv21_set_ops(NULL);
  assert(flux_v1_from_k6(&k6, &g_v1_k6) == FLUX_OK);
  assert(flux_v1_from_uv21(&uv, &g_v1_uv) == FLUX_OK);

  assert(flux_has(&g_v1_k6, FLUX_CAP_FSK_RX | FLUX_CAP_FSK_TX | FLUX_CAP_CARD_STORE));
  assert(flux_has(&g_v1_uv, FLUX_CAP_FSK_RX | FLUX_CAP_FSK_TX | FLUX_CAP_CARD_STORE | FLUX_CAP_COLOR_DISPLAY));

  /* 1. Startup probe detects stub builds on both K6 and UV-21. */
  flux_cardlink_v1_ctx_t k6_vctx = {0}, uv_vctx = {0};
  flux_cardlink_io_t k6_io, uv_io;
  flux_cardlink_io_from_v1(&k6_io, &k6_vctx, &g_v1_k6);
  flux_cardlink_io_from_v1(&uv_io, &uv_vctx, &g_v1_uv);

  g_k6_stub_fsk = 1;
  assert(flux_cardlink_probe_fsk(&k6_io) < 0);
  g_k6_stub_fsk = 0;
  assert(flux_cardlink_probe_fsk(&k6_io) == 0);

  g_uv_stub_fsk = 1;
  assert(flux_cardlink_probe_fsk(&uv_io) < 0);
  g_uv_stub_fsk = 0;
  assert(flux_cardlink_probe_fsk(&uv_io) == 0);

  /* 2. K6 -> UV-21 bidirectional transfer via flux_v1 (with swapped RX words + 1 dropped ACK). */
  assert(g_v1_k6.card_count() == 1);
  uint8_t k6_read_buf[128];
  uint32_t k6_read_len = 0;
  pxk6_card_t k6_card;
  assert(g_v1_k6.card_read_slot(0u, k6_read_buf, sizeof k6_read_buf, &k6_read_len) == FLUX_OK);
  assert(k6_read_len == card_len);
  assert(pxk6_card_open(k6_read_buf, k6_read_len, &k6_card) == 0);

  responder_reset(2);
  g_drop_next_uv21_ack = 1; /* force sender retransmit + receiver duplicate re-ACK */
  assert(flux_cardlink_send_record(&k6_io, k6_read_buf, k6_read_len, &k6_card) == 0);
  assert(g_rx_done == 1);
  assert(g_uv_card_len == card_len);
  assert(memcmp(g_uv_card, card_bytes, card_len) == 0);
  assert(g_uv_panel_rows == 92);

  /* 3. UV-21 -> K6 reverse bidirectional transfer reading from UV-21's KUL2 card slot! */
  assert(g_v1_uv.card_count() == 1);
  uint8_t uv_read_buf[128];
  uint32_t uv_read_len = 0;
  pxk6_card_t uv_card;
  assert(g_v1_uv.card_read_slot(0u, uv_read_buf, sizeof uv_read_buf, &uv_read_len) == 0);
  assert(uv_read_len == card_len);
  assert(pxk6_card_open(uv_read_buf, uv_read_len, &uv_card) == 0);

  responder_reset(1);
  assert(flux_cardlink_send_record(&uv_io, uv_read_buf, uv_read_len, &uv_card) == 0);
  assert(g_rx_done == 1);
  assert(g_v1_k6.card_count() == 2); /* slot 0 original + slot 1 received */
  uint8_t k6_slot1[128];
  uint32_t k6_slot1_len = 0;
  assert(g_v1_k6.card_read_slot(1u, k6_slot1, sizeof k6_slot1, &k6_slot1_len) == FLUX_OK);
  assert(k6_slot1_len == card_len && memcmp(k6_slot1, card_bytes, card_len) == 0);

  printf("cross-target flux_v1 cardlink: all checks passed\n");
  return 0;
}
