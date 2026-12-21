#include <assert.h>
#include <stdint.h>
#include <string.h>
#include "c/k6/card_record.h"
#include "c/k6/card_air.h"

static uint32_t be32(const uint8_t *p) {
  return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) |
         ((uint32_t)p[2] << 8) | (uint32_t)p[3];
}

int main(void) {
  /* 2x2 PXK6 card: 2-color palette (black=0,0,0; red=15,0,0), callsign="AG7SU", grid="CN85" */
  uint8_t rec[16 + 5 + 4 + 6 + 1 + 4];
  memset(rec, 0, sizeof rec);
  rec[0] = 'P'; rec[1] = 'X'; rec[2] = 'K'; rec[3] = '6'; rec[4] = 1;
  rec[6] = 0x00; rec[7] = 0x2a; /* card_id = 42 */
  rec[8] = 2; rec[9] = 2; /* 2x2 */
  rec[10] = 2; rec[11] = 1; /* 2 colors, 1 bpp */
  rec[12] = 5; rec[13] = 4; /* callsign/grid lengths */
  uint16_t payload = 5 + 4 + 6 + 1;
  rec[14] = (uint8_t)(payload >> 8); rec[15] = (uint8_t)(payload & 0xff);
  memcpy(rec + 16, "AG7SUCN85", 9);
  /* palette: entry 0 = (0,0,0), entry 1 = (15,0,0) */
  rec[25] = 0; rec[26] = 0; rec[27] = 0;
  rec[28] = 15; rec[29] = 0; rec[30] = 0;
  /* raster: row0 = [0, 1], row1 = [1, 0] -> 0b01100000 = 0x60 */
  rec[31] = 0x50; /* row0=[0,1], row1=[1,0] in top nibble */
  uint32_t crc = pxk6_crc32(rec, sizeof rec - 4);
  rec[sizeof rec - 4] = (uint8_t)(crc >> 24);
  rec[sizeof rec - 3] = (uint8_t)(crc >> 16);
  rec[sizeof rec - 2] = (uint8_t)(crc >> 8);
  rec[sizeof rec - 1] = (uint8_t)(crc & 0xff);

  pxk6_card_t card;
  assert(pxk6_card_open(rec, sizeof rec, &card) == 0);

  uint16_t row0[128], row64[128];
  assert(pxk6_card_render_rgb565_row(&card, 0, row0, 128, 128) == 0);
  /* Letterboxed top row uses palette[0] = 0x0000 */
  assert(row0[0] == 0x0000 && row0[127] == 0xF800);

  assert(pxk6_card_render_rgb565_row(&card, 64, row64, 128, 128) == 0);
  /* Red (15,0,0) -> r5=31, g6=0, b5=0 -> 0xF800 */
  assert(row64[64] == 0xF800 && row64[0] == 0x0000);

  /* Bounds checks */
  assert(pxk6_card_render_rgb565_row(&card, 128, row0, 128, 128) == -1);
  assert(pxk6_card_render_rgb565_row(NULL, 0, row0, 128, 128) == -1);

  /* Air frame round-trip */
  k6_card_air_frame_t f = { .kind = K6_CA_BEGIN, .transfer_id = 7, .sequence = 0 };
  k6_card_air_record_meta(f.payload, (uint16_t)sizeof rec, be32(rec + sizeof rec - 4));
  uint8_t wire[K6_CA_FRAME_BYTES];
  k6_card_air_frame_t out = {0};
  assert(k6_card_air_encode(&f, wire) == 0);
  assert(k6_card_air_decode(wire, &out) == 0);
  assert(out.transfer_id == 7 && out.kind == K6_CA_BEGIN);
  return 0;
}
