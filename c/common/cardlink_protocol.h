/* Portable PXK6 CardLink protocol engine (bidirectional stop-and-wait + passive RX fallback).
 *
 * Position-independent (-fropi safe): zero writable statics, zero libc/libgcc dependencies.
 * Shared across:
 *   - flux_v1_t (host & cross-target v1 shims)
 *   - K6M (.k6m on k6-fd6818b 0x4829 and k6-fd6818 0x4819 Orange K6)
 *   - U2M (.u2m on uv21 BK4829 0x4829 + ST7735 RGB565 via U2M API level 3)
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_CARDLINK_PROTOCOL_H
#define FLUX_CARDLINK_PROTOCOL_H

#include <stddef.h>
#include <stdint.h>
#include "flux_mod_v1.h"
#include "cardlink_rx.h"

#ifndef FLUX_CARDLINK_BAUD
#define FLUX_CARDLINK_BAUD 2400u
#endif
#define FLUX_CARDLINK_FSK_CFG (FLUX_CARDLINK_BAUD | (78u << 16))
#define FLUX_CARDLINK_CFG(baud) (((uint32_t)(baud)) | (78u << 16))
#define FLUX_CARDLINK_TIMEOUT_MS 3500u
#define FLUX_CARDLINK_RETRIES 3u
#define FLUX_CARDLINK_HOLD_MS 15000u
#define FLUX_CARDLINK_IDLE_LIMIT_MS 300000u

/* V2 large-frame air codec (64 B = 32 words, 56 B payload, 5.4x fewer RTTs than V1 16 B). */
#define FLUX_CL64_MAGIC 0xD7u
#define FLUX_CL64_FRAME_BYTES 64u
#define FLUX_CL64_WORDS 32u
#define FLUX_CL64_PAYLOAD_BYTES 56u

typedef struct {
  uint8_t kind;
  uint16_t transfer_id;
  uint16_t sequence;
  uint8_t payload[FLUX_CL64_PAYLOAD_BYTES];
} flux_cl64_frame_t;

static inline void flux_cl64_whiten(uint8_t buf[FLUX_CL64_FRAME_BYTES]) {
  for (unsigned i = 1u; i < FLUX_CL64_FRAME_BYTES; ++i)
    buf[i] ^= (uint8_t)((i & 1u) ? 0x55u : 0xAAu);
}

static inline int flux_cl64_encode(const flux_cl64_frame_t *f, uint8_t out[FLUX_CL64_FRAME_BYTES]) {
  uint16_t crc;
  if (!f || !out || f->kind < K6_CA_BEGIN || f->kind > K6_CA_NAK) return -1;
  out[0] = FLUX_CL64_MAGIC;
  out[1] = f->kind;
  out[2] = (uint8_t)f->transfer_id;
  out[3] = (uint8_t)(f->transfer_id >> 8);
  out[4] = (uint8_t)f->sequence;
  out[5] = (uint8_t)(f->sequence >> 8);
  for (unsigned i = 0; i < FLUX_CL64_PAYLOAD_BYTES; ++i) out[6u + i] = f->payload[i];
  crc = k6_card_air_crc16(out, FLUX_CL64_FRAME_BYTES - 2u);
  out[FLUX_CL64_FRAME_BYTES - 2u] = (uint8_t)crc;
  out[FLUX_CL64_FRAME_BYTES - 1u] = (uint8_t)(crc >> 8);
  flux_cl64_whiten(out);
  return 0;
}

static inline int flux_cl64_decode(const uint8_t in[FLUX_CL64_FRAME_BYTES], flux_cl64_frame_t *f) {
  uint8_t tmp[FLUX_CL64_FRAME_BYTES];
  uint16_t crc;
  if (!in || !f || in[0] != FLUX_CL64_MAGIC) return -1;
  for (unsigned i = 0; i < FLUX_CL64_FRAME_BYTES; ++i) tmp[i] = in[i];
  flux_cl64_whiten(tmp);
  if (tmp[1] < K6_CA_BEGIN || tmp[1] > K6_CA_NAK) return -1;
  crc = k6_card_air_crc16(tmp, FLUX_CL64_FRAME_BYTES - 2u);
  if (tmp[FLUX_CL64_FRAME_BYTES - 2u] != (uint8_t)crc ||
      tmp[FLUX_CL64_FRAME_BYTES - 1u] != (uint8_t)(crc >> 8))
    return -2;
  f->kind = tmp[1];
  f->transfer_id = (uint16_t)(tmp[2] | ((uint16_t)tmp[3] << 8));
  f->sequence = (uint16_t)(tmp[4] | ((uint16_t)tmp[5] << 8));
  for (unsigned i = 0; i < FLUX_CL64_PAYLOAD_BYTES; ++i) f->payload[i] = tmp[6u + i];
  return 0;
}

static inline void flux_cl64_raw_to_words(const uint8_t raw[FLUX_CL64_FRAME_BYTES],
                                          uint16_t words[FLUX_CL64_WORDS]) {
  for (unsigned i = 0; i < FLUX_CL64_WORDS; ++i)
    words[i] = (uint16_t)(((uint16_t)raw[2u * i] << 8) | raw[2u * i + 1u]);
}

static inline int flux_cl64_words_to_wire(const uint16_t words[FLUX_CL64_WORDS],
                                          uint8_t wire[FLUX_CL64_FRAME_BYTES]) {
  uint8_t swapped[FLUX_CL64_FRAME_BYTES];
  flux_cl64_frame_t f;
  for (unsigned i = 0; i < FLUX_CL64_WORDS; ++i) {
    wire[2u * i] = (uint8_t)(words[i] >> 8);
    wire[2u * i + 1u] = (uint8_t)words[i];
    swapped[2u * i] = (uint8_t)words[i];
    swapped[2u * i + 1u] = (uint8_t)(words[i] >> 8);
  }
  if (flux_cl64_decode(wire, &f) == 0) return 0;
  if (flux_cl64_decode(swapped, &f) == 0) {
    for (unsigned i = 0; i < FLUX_CL64_FRAME_BYTES; ++i) wire[i] = swapped[i];
    return 0;
  }
  return -1;
}

#define FLUX_CL_ERR_CANCEL (-10)
#define FLUX_CL_ERR_NO_CARD (-11)
#define FLUX_CL_ERR_TX (-12)
#define FLUX_CL_ERR_STOP (-13)
#define FLUX_CL_ERR_RAM (-14)
#define FLUX_CL_ERR_UI (-15)

typedef struct {
  void *ctx;
  uint32_t (*ms)(void *ctx);
  void (*delay_us)(void *ctx, uint32_t us);
  int (*user_stop)(void *ctx);
  int (*rx_start)(void *ctx, uint32_t cfg);
  int (*rx_poll_words)(void *ctx, uint16_t words[8], uint32_t cfg); /* 8=frame, 0=none, <0=err */
  void (*rx_stop)(void *ctx);
  int (*tx_words)(void *ctx, const uint16_t words[8], uint32_t cfg); /* NULL if RX-only */
  int (*card_store)(void *ctx, const uint8_t *record, uint32_t bytes); /* NULL if RAM-only */
  void (*on_progress)(void *ctx, int sending, uint32_t done, uint32_t total);
  void (*on_status)(void *ctx, const char *line);
  void (*on_complete)(void *ctx, const pxk6_card_t *card, const uint8_t *record, uint32_t bytes);
} flux_cardlink_io_t;

static inline void flux_cl_zero(void *dst, size_t n) {
#ifdef K6_MODULE_NO_LIBC
  memset(dst, 0, n);
#else
  uint8_t *d = (uint8_t *)dst;
  while (n--) *d++ = 0u;
#endif
}

static inline void flux_cl_copy(void *dst, const void *src, size_t n) {
#ifdef K6_MODULE_NO_LIBC
  memcpy(dst, src, n);
#else
  uint8_t *d = (uint8_t *)dst;
  const uint8_t *s = (const uint8_t *)src;
  while (n--) *d++ = *s++;
#endif
}

static inline int flux_cl_eq(const void *a, const void *b, size_t n) {
#ifdef K6_MODULE_NO_LIBC
  return memcmp(a, b, n) == 0;
#else
  const uint8_t *x = (const uint8_t *)a, *y = (const uint8_t *)b;
  while (n--) {
    if (*x++ != *y++) return 0;
  }
  return 1;
#endif
}

static inline void flux_cardlink_raw_to_words(const uint8_t raw[K6_CA_FRAME_BYTES],
                                              uint16_t words[8]) {
  for (unsigned i = 0; i < 8u; ++i)
    words[i] = (uint16_t)(((uint16_t)raw[2u * i] << 8) | raw[2u * i + 1u]);
}

static inline int flux_cardlink_parse_meta(const uint8_t payload[K6_CA_PAYLOAD_BYTES],
                                           size_t *bytes, uint32_t *crc) {
  *bytes = flux_cl_le16(payload);
  *crc = flux_cl_le32(payload + 2);
  return payload[6] == 1u && payload[7] == 0u &&
         *bytes >= PXK6_HEADER_BYTES + PXK6_CRC_BYTES &&
         *bytes <= PXK6_MAX_RECORD_BYTES;
}

/* Receive-only startup probe: catches stub builds (K6 4-pack, unconfigured Orange/UV-21)
   before entering BROWSE/RECEIVE. Never keys TX. */
static inline int flux_cardlink_probe_fsk(const flux_cardlink_io_t *io) {
  if (!io || !io->rx_start || !io->rx_stop) return FLUX_E_UNSUPPORTED;
  if (io->rx_start(io->ctx, FLUX_CARDLINK_FSK_CFG) < 0) {
    io->rx_stop(io->ctx);
    return -1;
  }
  io->rx_stop(io->ctx);
  return 0;
}

static inline int flux_cardlink_send_frame(const flux_cardlink_io_t *io,
                                           const uint8_t raw[K6_CA_FRAME_BYTES]) {
  uint16_t words[8];
  if (!io || !io->tx_words) return FLUX_E_UNSUPPORTED;
  if (io->rx_stop) io->rx_stop(io->ctx);
  flux_cardlink_raw_to_words(raw, words);
  return io->tx_words(io->ctx, words, FLUX_CARDLINK_FSK_CFG);
}

static inline int flux_cardlink_recv_frame(const flux_cardlink_io_t *io,
                                           uint8_t raw[K6_CA_FRAME_BYTES],
                                           uint32_t timeout_ms) {
  uint16_t words[8];
  uint32_t start;
  if (!io || !io->rx_start || !io->rx_poll_words || !io->rx_stop || !io->ms)
    return FLUX_E_UNSUPPORTED;
  start = io->ms(io->ctx);
  if (io->rx_start(io->ctx, FLUX_CARDLINK_FSK_CFG) < 0) return -2;
  while ((uint32_t)(io->ms(io->ctx) - start) < timeout_ms) {
    if (io->user_stop && io->user_stop(io->ctx)) {
      io->rx_stop(io->ctx);
      return -3;
    }
    if (io->rx_poll_words(io->ctx, words, FLUX_CARDLINK_FSK_CFG) == 8) {
      if (flux_cardlink_words_to_wire(words, raw) == 0) return 0;
    }
    if (io->delay_us) io->delay_us(io->ctx, 2000u);
  }
  io->rx_stop(io->ctx);
  return -1;
}

static inline int flux_cardlink_send_ctrl(const flux_cardlink_io_t *io, uint8_t kind,
                                          uint16_t transfer_id, uint16_t next_seq) {
  k6_card_air_frame_t f;
  uint8_t raw[K6_CA_FRAME_BYTES];
  flux_cl_zero(&f, sizeof f);
  f.kind = kind;
  f.transfer_id = transfer_id;
  f.sequence = next_seq;
  if (k6_card_air_encode(&f, raw) < 0) return -1;
  return flux_cardlink_send_frame(io, raw);
}

static inline int flux_cardlink_send_and_wait(const flux_cardlink_io_t *io,
                                              const uint8_t raw[K6_CA_FRAME_BYTES],
                                              uint16_t transfer_id, uint16_t next_seq) {
  uint8_t reply[K6_CA_FRAME_BYTES];
  k6_card_air_frame_t ack;
  for (unsigned attempt = 0; attempt < FLUX_CARDLINK_RETRIES; ++attempt) {
    if (io->user_stop && io->user_stop(io->ctx)) return -3;
    if (flux_cardlink_send_frame(io, raw) < 0) continue;
    if (flux_cardlink_recv_frame(io, reply, FLUX_CARDLINK_TIMEOUT_MS) < 0) continue;
    if (k6_card_air_decode(reply, &ack) < 0 || ack.transfer_id != transfer_id) continue;
    if (ack.kind == K6_CA_ACK && ack.sequence == next_seq) return 0;
    if (ack.kind == K6_CA_NAK && ack.sequence == (uint16_t)(next_seq - 1u)) continue;
  }
  return -1;
}

static inline int flux_cardlink_send_record(const flux_cardlink_io_t *io,
                                            const uint8_t *record, size_t bytes,
                                            const pxk6_card_t *card) {
  k6_card_air_frame_t f;
  uint8_t raw[K6_CA_FRAME_BYTES];
  uint32_t checksum;
  uint16_t transfer_id;
  uint16_t seq = 1u;
  int r;

  if (!io || !io->tx_words || !record || !card || bytes < PXK6_HEADER_BYTES + PXK6_CRC_BYTES ||
      bytes > PXK6_MAX_RECORD_BYTES)
    return FLUX_CL_ERR_TX;

  checksum = pxk6_crc32(record, bytes);
  transfer_id = (uint16_t)((io->ms ? io->ms(io->ctx) : 1u) ^ card->card_id ^ checksum);
  if (!transfer_id) transfer_id = 1u;

  flux_cl_zero(&f, sizeof f);
  f.kind = K6_CA_BEGIN;
  f.transfer_id = transfer_id;
  k6_card_air_record_meta(f.payload, (uint16_t)bytes, checksum);
  if (k6_card_air_encode(&f, raw) < 0) return FLUX_CL_ERR_TX;
  r = flux_cardlink_send_and_wait(io, raw, transfer_id, seq);
  if (r == -3) return FLUX_CL_ERR_CANCEL;
  if (r < 0) return FLUX_CL_ERR_TX;

  for (size_t off = 0; off < bytes; off += K6_CA_PAYLOAD_BYTES, ++seq) {
    size_t n = bytes - off < K6_CA_PAYLOAD_BYTES ? bytes - off : K6_CA_PAYLOAD_BYTES;
    flux_cl_zero(&f, sizeof f);
    f.kind = K6_CA_DATA;
    f.transfer_id = transfer_id;
    f.sequence = seq;
    flux_cl_copy(f.payload, record + off, n);
    if (k6_card_air_encode(&f, raw) < 0) return FLUX_CL_ERR_TX;
    r = flux_cardlink_send_and_wait(io, raw, transfer_id, (uint16_t)(seq + 1u));
    if (r == -3) return FLUX_CL_ERR_CANCEL;
    if (r < 0) return FLUX_CL_ERR_TX;
    if (io->on_progress)
      io->on_progress(io->ctx, 1, (uint32_t)(off + n), (uint32_t)bytes);
  }

  flux_cl_zero(&f, sizeof f);
  f.kind = K6_CA_END;
  f.transfer_id = transfer_id;
  f.sequence = seq;
  k6_card_air_record_meta(f.payload, (uint16_t)bytes, checksum);
  if (k6_card_air_encode(&f, raw) < 0) return FLUX_CL_ERR_TX;
  r = flux_cardlink_send_and_wait(io, raw, transfer_id, (uint16_t)(seq + 1u));
  if (r == -3) return FLUX_CL_ERR_CANCEL;
  if (r < 0) return FLUX_CL_ERR_TX;
  return 0;
}

static inline int flux_cardlink_receive_loop(const flux_cardlink_io_t *io,
                                             uint8_t *scratch, size_t scratch_bytes,
                                             int passive_only) {
  size_t length = 0, received = 0;
  uint32_t expected_crc = 0, last_frame, success_at = 0;
  uint16_t transfer_id = 0, expected_seq = 0;
  uint8_t raw[K6_CA_FRAME_BYTES];
  int active = 0, stored = 0;
  int can_tx;
  pxk6_card_t card;

  if (!io || !io->ms || !scratch || scratch_bytes < PXK6_MAX_RECORD_BYTES)
    return FLUX_CL_ERR_RAM;
  can_tx = (!passive_only && io->tx_words != NULL);
  last_frame = io->ms(io->ctx);

  for (;;) {
    k6_card_air_frame_t frame;
    size_t meta_len;
    uint32_t meta_crc;
    int rr = flux_cardlink_recv_frame(io, raw, FLUX_CARDLINK_TIMEOUT_MS);
    if (rr == -3) return FLUX_CL_ERR_STOP;
    if (rr == -2) return FLUX_CL_ERR_TX;
    if (rr < 0) {
      if (stored && (uint32_t)(io->ms(io->ctx) - success_at) > FLUX_CARDLINK_HOLD_MS)
        return 0;
      continue;
    }
    if (k6_card_air_decode(raw, &frame) < 0) continue;
    last_frame = io->ms(io->ctx);

    if (frame.kind == K6_CA_BEGIN && frame.sequence == 0u &&
        flux_cardlink_parse_meta(frame.payload, &meta_len, &meta_crc) &&
        scratch_bytes >= meta_len) {
      length = meta_len;
      expected_crc = meta_crc;
      received = 0;
      transfer_id = frame.transfer_id;
      expected_seq = 1u;
      active = 1;
      stored = 0;
      if (can_tx) flux_cardlink_send_ctrl(io, K6_CA_ACK, transfer_id, expected_seq);
      if (io->on_status) io->on_status(io->ctx, "Receiving full card");
      continue;
    }
    if (!active || frame.transfer_id != transfer_id) continue;

    if (frame.kind == K6_CA_DATA) {
      if (frame.sequence < expected_seq && frame.sequence > 0u) {
        size_t offset = (size_t)(frame.sequence - 1u) * K6_CA_PAYLOAD_BYTES;
        size_t count = length > offset ? length - offset : 0u;
        if (count > K6_CA_PAYLOAD_BYTES) count = K6_CA_PAYLOAD_BYTES;
        if (can_tx) {
          if (count && flux_cl_eq(scratch + offset, frame.payload, count))
            flux_cardlink_send_ctrl(io, K6_CA_ACK, transfer_id, expected_seq);
          else
            flux_cardlink_send_ctrl(io, K6_CA_NAK, transfer_id, expected_seq);
        }
        continue;
      }
      if (frame.sequence != expected_seq || stored || received >= length) {
        if (can_tx) flux_cardlink_send_ctrl(io, K6_CA_NAK, transfer_id, expected_seq);
        continue;
      }
      {
        size_t count = length - received;
        unsigned i;
        if (count > K6_CA_PAYLOAD_BYTES) count = K6_CA_PAYLOAD_BYTES;
        for (i = (unsigned)count; i < K6_CA_PAYLOAD_BYTES; ++i)
          if (frame.payload[i]) break;
        if (i != K6_CA_PAYLOAD_BYTES || !count) {
          if (can_tx) flux_cardlink_send_ctrl(io, K6_CA_NAK, transfer_id, expected_seq);
          continue;
        }
        flux_cl_copy(scratch + received, frame.payload, count);
        received += count;
        ++expected_seq;
      }
      if (can_tx) flux_cardlink_send_ctrl(io, K6_CA_ACK, transfer_id, expected_seq);
      if (io->on_progress)
        io->on_progress(io->ctx, 0, (uint32_t)received, (uint32_t)length);
      continue;
    }

    if (frame.kind == K6_CA_END && frame.sequence == expected_seq && received == length &&
        flux_cardlink_parse_meta(frame.payload, &meta_len, &meta_crc) &&
        meta_len == length && meta_crc == expected_crc &&
        pxk6_crc32(scratch, length) == expected_crc &&
        pxk6_card_open(scratch, length, &card) == 0) {
      if (io->card_store) {
        int slot = io->card_store(io->ctx, scratch, (uint32_t)length);
        if (slot < 0) {
          if (can_tx) flux_cardlink_send_ctrl(io, K6_CA_NAK, transfer_id, expected_seq);
          if (io->on_status) io->on_status(io->ctx, "STORE FAILED");
          continue;
        }
      }
      stored = 1;
      success_at = io->ms(io->ctx);
      ++expected_seq;
      if (can_tx) flux_cardlink_send_ctrl(io, K6_CA_ACK, transfer_id, expected_seq);
      if (io->on_complete) io->on_complete(io->ctx, &card, scratch, (uint32_t)length);
      if (!can_tx) return 0;
      continue;
    }

    if (stored && frame.kind == K6_CA_END && (uint16_t)(frame.sequence + 1u) == expected_seq) {
      if (can_tx) flux_cardlink_send_ctrl(io, K6_CA_ACK, transfer_id, expected_seq);
      if (io->on_complete) io->on_complete(io->ctx, &card, scratch, (uint32_t)length);
      success_at = io->ms(io->ctx);
      continue;
    }

    if (can_tx && frame.sequence >= expected_seq)
      flux_cardlink_send_ctrl(io, K6_CA_NAK, transfer_id, expected_seq);
    if ((uint32_t)(io->ms(io->ctx) - last_frame) > FLUX_CARDLINK_IDLE_LIMIT_MS)
      return -1;
  }
}

/* ---- flux_v1_t adapter (zero writable statics; caller owns v1_ctx on stack) ---- */

typedef struct {
  const flux_v1_t *api;
  int (*user_stop)(void *user_ctx);
  void (*on_progress)(void *user_ctx, int sending, uint32_t done, uint32_t total);
  void (*on_status)(void *user_ctx, const char *line);
  void (*on_complete)(void *user_ctx, const pxk6_card_t *card, const uint8_t *rec, uint32_t n);
  void *user_ctx;
} flux_cardlink_v1_ctx_t;

static inline uint32_t flux_cl_v1_ms(void *c) {
  const flux_cardlink_v1_ctx_t *vc = (const flux_cardlink_v1_ctx_t *)c;
  return (vc && vc->api && vc->api->ms) ? vc->api->ms() : 0u;
}
static inline void flux_cl_v1_delay(void *c, uint32_t us) {
  const flux_cardlink_v1_ctx_t *vc = (const flux_cardlink_v1_ctx_t *)c;
  if (vc && vc->api && vc->api->delay_us) vc->api->delay_us(us);
}
static inline int flux_cl_v1_stop(void *c) {
  const flux_cardlink_v1_ctx_t *vc = (const flux_cardlink_v1_ctx_t *)c;
  if (!vc || !vc->api) return 1;
  if (vc->api->cancel_requested && vc->api->cancel_requested()) return 1;
  return vc->user_stop ? vc->user_stop(vc->user_ctx) : 0;
}
static inline int flux_cl_v1_rx_start(void *c, uint32_t cfg) {
  const flux_cardlink_v1_ctx_t *vc = (const flux_cardlink_v1_ctx_t *)c;
  if (!vc || !flux_has(vc->api, FLUX_CAP_FSK_RX) || !vc->api->fsk_rx_start)
    return FLUX_E_UNSUPPORTED;
  return vc->api->fsk_rx_start(cfg & 0xFFFFu, (uint16_t)((cfg >> 16) & 0xFFu));
}
static inline int flux_cl_v1_rx_poll(void *c, uint16_t words[8], uint32_t cfg) {
  const flux_cardlink_v1_ctx_t *vc = (const flux_cardlink_v1_ctx_t *)c;
  (void)cfg;
  if (!vc || !flux_has(vc->api, FLUX_CAP_FSK_RX) || !vc->api->fsk_rx_ready || !vc->api->fsk_rx_read)
    return FLUX_E_UNSUPPORTED;
  if (!vc->api->fsk_rx_ready()) return 0;
  return vc->api->fsk_rx_read(words, 8u);
}
static inline void flux_cl_v1_rx_stop(void *c) {
  const flux_cardlink_v1_ctx_t *vc = (const flux_cardlink_v1_ctx_t *)c;
  if (vc && vc->api && vc->api->fsk_rx_stop) vc->api->fsk_rx_stop();
}
static inline int flux_cl_v1_tx_words(void *c, const uint16_t words[8], uint32_t cfg) {
  const flux_cardlink_v1_ctx_t *vc = (const flux_cardlink_v1_ctx_t *)c;
  int r;
  if (!vc || !flux_has(vc->api, FLUX_CAP_FSK_TX) || !flux_has(vc->api, FLUX_CAP_TX) ||
      !vc->api->tx_on || !vc->api->tx_off || !vc->api->fsk_tx_frame)
    return FLUX_E_UNSUPPORTED;
  r = vc->api->tx_on(1800u);
  if (r < 0) return r;
  r = vc->api->fsk_tx_frame(words, 8u, cfg);
  vc->api->tx_off();
  return r;
}
static inline int flux_cl_v1_store(void *c, const uint8_t *record, uint32_t bytes) {
  const flux_cardlink_v1_ctx_t *vc = (const flux_cardlink_v1_ctx_t *)c;
  if (!vc || !flux_has(vc->api, FLUX_CAP_CARD_STORE) || !vc->api->card_store_record)
    return FLUX_E_UNSUPPORTED;
  return vc->api->card_store_record(record, bytes);
}
static inline void flux_cl_v1_progress(void *c, int sending, uint32_t done, uint32_t total) {
  const flux_cardlink_v1_ctx_t *vc = (const flux_cardlink_v1_ctx_t *)c;
  if (vc && vc->on_progress) vc->on_progress(vc->user_ctx, sending, done, total);
}
static inline void flux_cl_v1_status(void *c, const char *line) {
  const flux_cardlink_v1_ctx_t *vc = (const flux_cardlink_v1_ctx_t *)c;
  if (vc && vc->on_status) vc->on_status(vc->user_ctx, line);
}
static inline void flux_cl_v1_complete(void *c, const pxk6_card_t *card,
                                       const uint8_t *rec, uint32_t n) {
  const flux_cardlink_v1_ctx_t *vc = (const flux_cardlink_v1_ctx_t *)c;
  if (vc && vc->on_complete) vc->on_complete(vc->user_ctx, card, rec, n);
}

static inline void flux_cardlink_io_from_v1(flux_cardlink_io_t *io,
                                            flux_cardlink_v1_ctx_t *vctx,
                                            const flux_v1_t *api) {
  flux_cl_zero(io, sizeof(*io));
  vctx->api = api;
  io->ctx = vctx;
  io->ms = flux_cl_v1_ms;
  io->delay_us = flux_cl_v1_delay;
  io->user_stop = flux_cl_v1_stop;
  io->rx_start = flux_cl_v1_rx_start;
  io->rx_poll_words = flux_cl_v1_rx_poll;
  io->rx_stop = flux_cl_v1_rx_stop;
  if (flux_has(api, FLUX_CAP_FSK_TX) && flux_has(api, FLUX_CAP_TX))
    io->tx_words = flux_cl_v1_tx_words;
  if (flux_has(api, FLUX_CAP_CARD_STORE))
    io->card_store = flux_cl_v1_store;
  io->on_progress = flux_cl_v1_progress;
  io->on_status = flux_cl_v1_status;
  io->on_complete = flux_cl_v1_complete;
}

/* ---- V2 64-byte (32-word, 56-byte payload) runtime-baud protocol ---- */
static inline int flux_cl64_send_frame(const flux_cardlink_io_t *io, uint32_t cfg,
                                       const uint8_t raw[FLUX_CL64_FRAME_BYTES]) {
  uint16_t words[FLUX_CL64_WORDS];
  if (!io || !io->tx_words) return FLUX_E_UNSUPPORTED;
  if (io->rx_stop) io->rx_stop(io->ctx);
  flux_cl64_raw_to_words(raw, words);
  return io->tx_words(io->ctx, words, cfg);
}

static inline int flux_cl64_recv_frame(const flux_cardlink_io_t *io, uint32_t cfg,
                                       uint8_t raw[FLUX_CL64_FRAME_BYTES],
                                       uint32_t timeout_ms) {
  uint16_t words[FLUX_CL64_WORDS];
  uint32_t start;
  if (!io || !io->rx_start || !io->rx_poll_words || !io->rx_stop || !io->ms)
    return FLUX_E_UNSUPPORTED;
  start = io->ms(io->ctx);
  if (io->rx_start(io->ctx, cfg) < 0) return -2;
  while ((uint32_t)(io->ms(io->ctx) - start) < timeout_ms) {
    if (io->user_stop && io->user_stop(io->ctx)) {
      io->rx_stop(io->ctx);
      return -3;
    }
    if (io->rx_poll_words(io->ctx, words, cfg) == (int)FLUX_CL64_WORDS) {
      if (flux_cl64_words_to_wire(words, raw) == 0) return 0;
      if (io->rx_start(io->ctx, cfg) < 0) return -2;
    }
    if (io->delay_us) io->delay_us(io->ctx, 2000u);
  }
  io->rx_stop(io->ctx);
  return -1;
}

static inline int flux_cl64_send_ctrl(const flux_cardlink_io_t *io, uint32_t cfg,
                                      uint8_t kind, uint16_t transfer_id, uint16_t next_seq) {
  flux_cl64_frame_t f;
  uint8_t raw[FLUX_CL64_FRAME_BYTES];
  flux_cl_zero(&f, sizeof f);
  f.kind = kind;
  f.transfer_id = transfer_id;
  f.sequence = next_seq;
  if (flux_cl64_encode(&f, raw) < 0) return -1;
  return flux_cl64_send_frame(io, cfg, raw);
}

static inline int flux_cl64_send_and_wait(const flux_cardlink_io_t *io, uint32_t cfg,
                                          const uint8_t raw[FLUX_CL64_FRAME_BYTES],
                                          uint16_t transfer_id, uint16_t next_seq) {
  uint8_t reply[FLUX_CL64_FRAME_BYTES];
  flux_cl64_frame_t ack;
  for (unsigned attempt = 0; attempt < FLUX_CARDLINK_RETRIES; ++attempt) {
    if (io->user_stop && io->user_stop(io->ctx)) return -3;
    if (flux_cl64_send_frame(io, cfg, raw) < 0) continue;
    if (flux_cl64_recv_frame(io, cfg, reply, FLUX_CARDLINK_TIMEOUT_MS) < 0) continue;
    if (flux_cl64_decode(reply, &ack) < 0 || ack.transfer_id != transfer_id) continue;
    if (ack.kind == K6_CA_ACK && ack.sequence == next_seq) return 0;
    if (ack.kind == K6_CA_NAK && ack.sequence == (uint16_t)(next_seq - 1u)) continue;
  }
  return -1;
}

static inline int flux_cl64_send_record(const flux_cardlink_io_t *io, uint32_t cfg,
                                        const uint8_t *record, size_t bytes,
                                        const pxk6_card_t *card) {
  flux_cl64_frame_t f;
  uint8_t raw[FLUX_CL64_FRAME_BYTES];
  uint32_t checksum;
  uint16_t transfer_id, seq = 1u;
  int r;
  if (!io || !io->tx_words || !record || !card ||
      bytes < PXK6_HEADER_BYTES + PXK6_CRC_BYTES || bytes > PXK6_MAX_RECORD_BYTES)
    return FLUX_CL_ERR_TX;
  checksum = pxk6_crc32(record, bytes);
  transfer_id = (uint16_t)((io->ms ? io->ms(io->ctx) : 1u) ^ card->card_id ^ checksum);
  if (!transfer_id) transfer_id = 1u;

  flux_cl_zero(&f, sizeof f);
  f.kind = K6_CA_BEGIN;
  f.transfer_id = transfer_id;
  k6_card_air_record_meta(f.payload, (uint16_t)bytes, checksum);
  if (flux_cl64_encode(&f, raw) < 0) return FLUX_CL_ERR_TX;
  r = flux_cl64_send_and_wait(io, cfg, raw, transfer_id, seq);
  if (r == -3) return FLUX_CL_ERR_CANCEL;
  if (r < 0) return FLUX_CL_ERR_TX;

  for (size_t off = 0; off < bytes; off += FLUX_CL64_PAYLOAD_BYTES, ++seq) {
    size_t n = bytes - off < FLUX_CL64_PAYLOAD_BYTES ? bytes - off : FLUX_CL64_PAYLOAD_BYTES;
    flux_cl_zero(&f, sizeof f);
    f.kind = K6_CA_DATA;
    f.transfer_id = transfer_id;
    f.sequence = seq;
    flux_cl_copy(f.payload, record + off, n);
    if (flux_cl64_encode(&f, raw) < 0) return FLUX_CL_ERR_TX;
    r = flux_cl64_send_and_wait(io, cfg, raw, transfer_id, (uint16_t)(seq + 1u));
    if (r == -3) return FLUX_CL_ERR_CANCEL;
    if (r < 0) return FLUX_CL_ERR_TX;
    if (io->on_progress)
      io->on_progress(io->ctx, 1, (uint32_t)(off + n), (uint32_t)bytes);
  }

  flux_cl_zero(&f, sizeof f);
  f.kind = K6_CA_END;
  f.transfer_id = transfer_id;
  f.sequence = seq;
  k6_card_air_record_meta(f.payload, (uint16_t)bytes, checksum);
  if (flux_cl64_encode(&f, raw) < 0) return FLUX_CL_ERR_TX;
  r = flux_cl64_send_and_wait(io, cfg, raw, transfer_id, (uint16_t)(seq + 1u));
  if (r == -3) return FLUX_CL_ERR_CANCEL;
  if (r < 0) return FLUX_CL_ERR_TX;
  return 0;
}

static inline int flux_cl64_receive_loop(const flux_cardlink_io_t *io, uint32_t cfg,
                                         uint8_t *scratch, size_t scratch_bytes,
                                         int passive_only) {
  size_t length = 0, received = 0;
  uint32_t expected_crc = 0, last_frame, success_at = 0;
  uint16_t transfer_id = 0, expected_seq = 0;
  uint8_t raw[FLUX_CL64_FRAME_BYTES];
  int active = 0, stored = 0, can_tx;
  pxk6_card_t card;
  if (!io || !io->ms || !scratch || scratch_bytes < PXK6_MAX_RECORD_BYTES)
    return FLUX_CL_ERR_RAM;
  can_tx = (!passive_only && io->tx_words != NULL);
  last_frame = io->ms(io->ctx);

  for (;;) {
    flux_cl64_frame_t frame;
    size_t meta_len;
    uint32_t meta_crc;
    int rr = flux_cl64_recv_frame(io, cfg, raw, FLUX_CARDLINK_TIMEOUT_MS);
    if (rr == -3) return FLUX_CL_ERR_STOP;
    if (rr == -2) return FLUX_CL_ERR_TX;
    if (rr < 0) {
      if (stored && (uint32_t)(io->ms(io->ctx) - success_at) > FLUX_CARDLINK_HOLD_MS)
        return 0;
      continue;
    }
    if (flux_cl64_decode(raw, &frame) < 0) continue;
    last_frame = io->ms(io->ctx);

    if (frame.kind == K6_CA_BEGIN && frame.sequence == 0u &&
        flux_cardlink_parse_meta(frame.payload, &meta_len, &meta_crc) &&
        scratch_bytes >= meta_len) {
      length = meta_len;
      expected_crc = meta_crc;
      received = 0;
      transfer_id = frame.transfer_id;
      expected_seq = 1u;
      active = 1;
      stored = 0;
      if (can_tx) flux_cl64_send_ctrl(io, cfg, K6_CA_ACK, transfer_id, expected_seq);
      if (io->on_status) io->on_status(io->ctx, "Receiving full card");
      continue;
    }
    if (!active || frame.transfer_id != transfer_id) continue;

    if (frame.kind == K6_CA_DATA) {
      if (frame.sequence < expected_seq && frame.sequence > 0u) {
        size_t offset = (size_t)(frame.sequence - 1u) * FLUX_CL64_PAYLOAD_BYTES;
        size_t count = length > offset ? length - offset : 0u;
        if (count > FLUX_CL64_PAYLOAD_BYTES) count = FLUX_CL64_PAYLOAD_BYTES;
        if (can_tx) {
          if (count && flux_cl_eq(scratch + offset, frame.payload, count))
            flux_cl64_send_ctrl(io, cfg, K6_CA_ACK, transfer_id, expected_seq);
          else
            flux_cl64_send_ctrl(io, cfg, K6_CA_NAK, transfer_id, expected_seq);
        }
        continue;
      }
      if (frame.sequence != expected_seq || stored || received >= length) {
        if (can_tx) flux_cl64_send_ctrl(io, cfg, K6_CA_NAK, transfer_id, expected_seq);
        continue;
      }
      {
        size_t count = length - received;
        if (count > FLUX_CL64_PAYLOAD_BYTES) count = FLUX_CL64_PAYLOAD_BYTES;
        if (!count) {
          if (can_tx) flux_cl64_send_ctrl(io, cfg, K6_CA_NAK, transfer_id, expected_seq);
          continue;
        }
        flux_cl_copy(scratch + received, frame.payload, count);
        received += count;
        ++expected_seq;
      }
      if (can_tx) flux_cl64_send_ctrl(io, cfg, K6_CA_ACK, transfer_id, expected_seq);
      if (io->on_progress)
        io->on_progress(io->ctx, 0, (uint32_t)received, (uint32_t)length);
      continue;
    }

    if (frame.kind == K6_CA_END && frame.sequence == expected_seq && received == length &&
        flux_cardlink_parse_meta(frame.payload, &meta_len, &meta_crc) &&
        meta_len == length && meta_crc == expected_crc &&
        pxk6_crc32(scratch, length) == expected_crc &&
        pxk6_card_open(scratch, length, &card) == 0) {
      if (io->card_store) {
        int slot = io->card_store(io->ctx, scratch, (uint32_t)length);
        if (slot < 0) {
          if (can_tx) flux_cl64_send_ctrl(io, cfg, K6_CA_NAK, transfer_id, expected_seq);
          if (io->on_status) io->on_status(io->ctx, "STORE FAILED");
          continue;
        }
      }
      stored = 1;
      success_at = io->ms(io->ctx);
      ++expected_seq;
      if (can_tx) flux_cl64_send_ctrl(io, cfg, K6_CA_ACK, transfer_id, expected_seq);
      if (io->on_complete) io->on_complete(io->ctx, &card, scratch, (uint32_t)length);
      continue;
    }
    if (stored && frame.kind == K6_CA_END && frame.sequence + 1u == expected_seq) {
      if (can_tx) flux_cl64_send_ctrl(io, cfg, K6_CA_ACK, transfer_id, expected_seq);
      if (io->on_complete) io->on_complete(io->ctx, &card, scratch, (uint32_t)length);
      success_at = io->ms(io->ctx);
      continue;
    }
    if (can_tx && frame.sequence >= expected_seq)
      flux_cl64_send_ctrl(io, cfg, K6_CA_NAK, transfer_id, expected_seq);
    if ((uint32_t)(io->ms(io->ctx) - last_frame) > FLUX_CARDLINK_IDLE_LIMIT_MS)
      return -1;
  }
}

#endif
