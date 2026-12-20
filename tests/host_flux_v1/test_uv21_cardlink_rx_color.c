#include <assert.h>
#include <stdint.h>
#include <string.h>
#include "c/k6/card_record.h"
#include "c/k6/card_air.h"

/* Passive UV-21 reassembler: buffers up to PXK6_MAX_RECORD_BYTES without TX/ACK. */
typedef struct {
  uint8_t buf[PXK6_MAX_RECORD_BYTES];
  uint16_t transfer_id;
  uint16_t expected_seq;
  uint16_t total_bytes;
  uint32_t expected_crc;
  uint8_t active;
  uint8_t complete;
} uv21_cardlink_rx_t;

static uint32_t be32(const uint8_t *p) {
  return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) |
         ((uint32_t)p[2] << 8) | (uint32_t)p[3];
}
static uint16_t le16(const uint8_t *p) {
  return (uint16_t)(p[0] | ((uint16_t)p[1] << 8));
}
static uint32_t le32(const uint8_t *p) {
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
         ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static int uv21_cardlink_feed(uv21_cardlink_rx_t *rx, const uint8_t wire[K6_CA_FRAME_BYTES]) {
  k6_card_air_frame_t f;
  if (k6_card_air_decode(wire, &f) < 0) return -1;
  if (f.kind == K6_CA_BEGIN) {
    uint16_t n = le16(f.payload);
    uint32_t crc = le32(f.payload + 2);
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
    memcpy(rx->buf + off, f.payload, take);
    rx->expected_seq++;
    return 1;
  }
  if (f.kind == K6_CA_END) {
    size_t max_off = (size_t)(f.sequence - 1u) * K6_CA_PAYLOAD_BYTES;
    uint16_t end_n = le16(f.payload);
    uint32_t end_crc = le32(f.payload + 2);
    if (f.sequence != rx->expected_seq || max_off < rx->total_bytes) return -5;
    if (end_n != rx->total_bytes || end_crc != rx->expected_crc) return -7;
    if (rx->total_bytes < PXK6_CRC_BYTES || pxk6_crc32(rx->buf, rx->total_bytes - PXK6_CRC_BYTES) != rx->expected_crc) return -6;
    rx->complete = 1;
    return 2;
  }
  return 0;
}

int main(void) {
  /* Build a 2x2 PXK6 card with green (0,15,0) and blue (0,0,15) in RGB444 */
  uint8_t rec[16 + 5 + 4 + 6 + 1 + 4];
  memset(rec, 0, sizeof rec);
  rec[0] = 'P'; rec[1] = 'X'; rec[2] = 'K'; rec[3] = '6'; rec[4] = 1;
  rec[6] = 0; rec[7] = 99;
  rec[8] = 2; rec[9] = 2;
  rec[10] = 2; rec[11] = 1;
  rec[12] = 5; rec[13] = 4;
  uint16_t payload = 5 + 4 + 6 + 1;
  rec[14] = (uint8_t)(payload >> 8); rec[15] = (uint8_t)(payload & 0xff);
  memcpy(rec + 16, "AG7SUCN85", 9);
  /* palette[0] = green (0,15,0) -> 0x07E0; palette[1] = blue (0,0,15) -> 0x001F */
  rec[26] = 15;
  rec[30] = 15;
  rec[31] = 0x50; /* row0=[0,1], row1=[0,1] */
  uint32_t crc = pxk6_crc32(rec, sizeof rec - 4);
  rec[sizeof rec - 4] = (uint8_t)(crc >> 24);
  rec[sizeof rec - 3] = (uint8_t)(crc >> 16);
  rec[sizeof rec - 2] = (uint8_t)(crc >> 8);
  rec[sizeof rec - 1] = (uint8_t)(crc & 0xff);

  uv21_cardlink_rx_t rx = {0};
  uint8_t wire[K6_CA_FRAME_BYTES];
  k6_card_air_frame_t f = { .kind = K6_CA_BEGIN, .transfer_id = 0x1234, .sequence = 0 };
  k6_card_air_record_meta(f.payload, (uint16_t)sizeof rec, be32(rec + sizeof rec - 4));
  assert(k6_card_air_encode(&f, wire) == 0);
  assert(uv21_cardlink_feed(&rx, wire) == 1);

  uint16_t seq = 1;
  for (size_t off = 0; off < sizeof rec; off += K6_CA_PAYLOAD_BYTES, ++seq) {
    size_t rem = sizeof rec - off;
    size_t take = rem < K6_CA_PAYLOAD_BYTES ? rem : K6_CA_PAYLOAD_BYTES;
    memset(&f, 0, sizeof f);
    f.kind = K6_CA_DATA;
    f.transfer_id = 0x1234;
    f.sequence = seq;
    memcpy(f.payload, rec + off, take);
    assert(k6_card_air_encode(&f, wire) == 0);
    assert(uv21_cardlink_feed(&rx, wire) == 1);
  }

  memset(&f, 0, sizeof f);
  f.kind = K6_CA_END;
  f.transfer_id = 0x1234;
  f.sequence = seq;
  k6_card_air_record_meta(f.payload, (uint16_t)sizeof rec, be32(rec + sizeof rec - 4));
  assert(k6_card_air_encode(&f, wire) == 0);
  assert(uv21_cardlink_feed(&rx, wire) == 2);

  pxk6_card_t card;
  assert(pxk6_card_open(rx.buf, rx.total_bytes, &card) == 0);

  uint16_t row[128];
  assert(pxk6_card_render_rgb565_row(&card, 64, row, 128, 128) == 0);
  assert(row[0] == 0x07E0);   /* green */
  assert(row[127] == 0x001F); /* blue */
  return 0;
}
