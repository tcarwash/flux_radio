#include <assert.h>
#include <stdint.h>
#include <string.h>
#include "c/common/cardlink_rx.h"
#include "c/k6/card_record.h"
#include "c/k6/card_air.h"

static uint32_t be32(const uint8_t *p) {
  return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) |
         ((uint32_t)p[2] << 8) | (uint32_t)p[3];
}

int main(void) {
  /* 2x2 PXK6 card: green (0,15,0) -> 0x07E0, blue (0,0,15) -> 0x001F */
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
  rec[26] = 15;
  rec[30] = 15;
  rec[31] = 0x50;
  uint32_t crc = pxk6_crc32(rec, sizeof rec - 4);
  rec[sizeof rec - 4] = (uint8_t)(crc >> 24);
  rec[sizeof rec - 3] = (uint8_t)(crc >> 16);
  rec[sizeof rec - 2] = (uint8_t)(crc >> 8);
  rec[sizeof rec - 1] = (uint8_t)(crc & 0xff);

  flux_cardlink_rx_t rx;
  flux_cardlink_rx_reset(&rx);

  uint8_t wire[K6_CA_FRAME_BYTES];
  k6_card_air_frame_t f = { .kind = K6_CA_BEGIN, .transfer_id = 0x1234, .sequence = 0 };
  k6_card_air_record_meta(f.payload, (uint16_t)sizeof rec, be32(rec + sizeof rec - 4));
  assert(k6_card_air_encode(&f, wire) == 0);
  assert(flux_cardlink_rx_feed(&rx, wire) == 1);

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
    assert(flux_cardlink_rx_feed(&rx, wire) == 1);
  }

  memset(&f, 0, sizeof f);
  f.kind = K6_CA_END;
  f.transfer_id = 0x1234;
  f.sequence = seq;
  k6_card_air_record_meta(f.payload, (uint16_t)sizeof rec, be32(rec + sizeof rec - 4));
  assert(k6_card_air_encode(&f, wire) == 0);
  assert(flux_cardlink_rx_feed(&rx, wire) == 2);

  pxk6_card_t card;
  assert(pxk6_card_open(rx.buf, rx.total_bytes, &card) == 0);

  uint16_t row[128];
  assert(pxk6_card_render_rgb565_row(&card, 64, row, 128, 128) == 0);
  assert(row[0] == 0x07E0);
  assert(row[127] == 0x001F);
  return 0;
}
