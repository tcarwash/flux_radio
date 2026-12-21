/* Passive PXK6 CardLink frame reassembler (no TX, no ACK/NAK, no flash write).
   Shared by host tests and UV-21 U2M receive modules. SPDX-License-Identifier: MIT */
#ifndef FLUX_CARDLINK_RX_H
#define FLUX_CARDLINK_RX_H
#include <stddef.h>
#include <stdint.h>
#ifndef K6_MODULE_NO_LIBC
#include <string.h>
#endif
#include "../k6/card_record.h"
#include "../k6/card_air.h"

typedef struct {
  uint8_t buf[PXK6_MAX_RECORD_BYTES];
  uint16_t transfer_id;
  uint16_t expected_seq;
  uint16_t total_bytes;
  uint32_t expected_crc;
  uint8_t active;
  uint8_t complete;
} flux_cardlink_rx_t;

static inline uint16_t flux_cl_le16(const uint8_t *p) {
  return (uint16_t)(p[0] | ((uint16_t)p[1] << 8));
}

static inline uint32_t flux_cl_le32(const uint8_t *p) {
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
         ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

/* Turn 8 FIFO words into a 16-byte frame. FD6818B/BK48xx FIFO byte order is not yet
   confirmed on air, so accept either orientation, as the K6 receiver does. Returns 0 when
   one orientation decodes. */
static inline int flux_cardlink_words_to_wire(const uint16_t words[8],
                                              uint8_t wire[K6_CA_FRAME_BYTES]) {
  uint8_t swapped[K6_CA_FRAME_BYTES];
  k6_card_air_frame_t f;
  for (unsigned i = 0; i < 8u; ++i) {
    wire[2u * i] = (uint8_t)(words[i] >> 8);
    wire[2u * i + 1u] = (uint8_t)words[i];
    swapped[2u * i] = (uint8_t)words[i];
    swapped[2u * i + 1u] = (uint8_t)(words[i] >> 8);
  }
  if (k6_card_air_decode(wire, &f) == 0) return 0;
  if (k6_card_air_decode(swapped, &f) == 0) {
    memcpy(wire, swapped, K6_CA_FRAME_BYTES);
    return 0;
  }
  return -1;
}

static inline void flux_cardlink_rx_reset(flux_cardlink_rx_t *rx) {
  if (rx) memset(rx, 0, sizeof *rx);
}

/* Returns: 0 ignored/non-transfer frame, 1 accepted BEGIN/DATA, 2 complete & CRC OK,
   negative on protocol/CRC error. */
static inline int flux_cardlink_rx_feed(flux_cardlink_rx_t *rx,
                                          const uint8_t wire[K6_CA_FRAME_BYTES]) {
  k6_card_air_frame_t f;
  if (!rx || !wire) return -1;
  if (k6_card_air_decode(wire, &f) < 0) return -1;
  if (f.kind == K6_CA_BEGIN) {
    uint16_t n = flux_cl_le16(f.payload);
    uint32_t crc = flux_cl_le32(f.payload + 2);
    if (f.sequence != 0 || f.payload[6] != 1 || f.payload[7] != 0 ||
        n < PXK6_HEADER_BYTES + PXK6_CRC_BYTES || n > PXK6_MAX_RECORD_BYTES)
      return -2;
    memset(rx, 0, sizeof *rx);
    rx->transfer_id = f.transfer_id;
    rx->total_bytes = n;
    rx->expected_crc = crc;
    rx->expected_seq = 1;
    rx->active = 1;
    return 1;
  }
  if (!rx->active || rx->complete || f.transfer_id != rx->transfer_id) return -3;
  if (f.kind == K6_CA_DATA) {
    size_t off = (size_t)(f.sequence - 1u) * K6_CA_PAYLOAD_BYTES;
    size_t rem = (size_t)rx->total_bytes - off;
    size_t take = rem < K6_CA_PAYLOAD_BYTES ? rem : K6_CA_PAYLOAD_BYTES;
    if (f.sequence != rx->expected_seq || off >= rx->total_bytes) return -4;
    for (size_t i = take; i < K6_CA_PAYLOAD_BYTES; ++i)
      if (f.payload[i]) return -4;
    memcpy(rx->buf + off, f.payload, take);
    rx->expected_seq++;
    return 1;
  }
  if (f.kind == K6_CA_END) {
    size_t max_off = (size_t)(f.sequence - 1u) * K6_CA_PAYLOAD_BYTES;
    uint16_t end_n = flux_cl_le16(f.payload);
    uint32_t end_crc = flux_cl_le32(f.payload + 2);
    if (f.sequence != rx->expected_seq || max_off < rx->total_bytes) return -5;
    if (end_n != rx->total_bytes || end_crc != rx->expected_crc) return -7;
    /* BEGIN/END carry CRC32 over the whole record, inner CRC included, exactly as the K6
       sender (cardlink.c send_card) and tools/k6_cardlink_rx.py compute it. The record's
       own inner CRC is checked separately by pxk6_card_open(). */
    if (rx->total_bytes < PXK6_HEADER_BYTES + PXK6_CRC_BYTES ||
        pxk6_crc32(rx->buf, rx->total_bytes) != rx->expected_crc)
      return -6;
    rx->complete = 1;
    return 2;
  }
  return 0;
}
#endif
