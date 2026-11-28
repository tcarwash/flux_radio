/* Flux Radio Arcade v1 packet envelope, no RF access or modem coupling.
 * Compatible with tools/k6_radio_arcade.py: 35 bytes, CRC-16/CCITT-FALSE.
 * The payload must be carried by an independently authorized packet modem;
 * these routines do not transmit, receive, key PTT or open the serial port.
 * SPDX-License-Identifier: MIT */
#ifndef K6_ARCADE_WIRE_H
#define K6_ARCADE_WIRE_H
#include <stdint.h>
#define K6_ARC_FRAME_LEN 35u
#define K6_ARC_MOVE 1u
#define K6_ARC_ACK 2u
#define K6_ARC_GAME_NIM 1u

typedef struct {
  uint8_t kind;
  uint32_t session;
  uint16_t turn;
  uint8_t sender[8]; /* 3..8 uppercase alphanumerics, optional NUL suffix */
  uint8_t receiver[8];
  uint32_t state_tag; /* consistency only, NOT authenticated */
  uint8_t action;
} k6_arc_frame_t;

static inline uint16_t k6_arc_crc16(const uint8_t *b, unsigned n) {
  uint16_t crc = 0xFFFFu;
  unsigned i, k;
  for (i = 0; i < n; i++) {
    crc ^= (uint16_t)b[i] << 8;
    for (k = 0; k < 8; k++)
      crc = (uint16_t)((crc << 1) ^ ((crc & 0x8000u) ? 0x1021u : 0u));
  }
  return crc;
}

static inline int k6_arc_call_valid(const uint8_t b[8]) {
  unsigned i, n = 0, letters = 0, digits = 0, padding = 0;
  for (i = 0; i < 8; i++) {
    uint8_t c = b[i];
    if (!c) { padding = 1; continue; }
    if (padding) return 0;
    if (c >= 'A' && c <= 'Z') letters++;
    else if (c >= '0' && c <= '9') digits++;
    else return 0;
    n++;
  }
  return n >= 3 && letters && digits;
}

static inline uint32_t k6_arc_read_u32(const uint8_t *p) {
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
         ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static inline void k6_arc_write_u32(uint8_t *p, uint32_t n) {
  p[0] = (uint8_t)n;
  p[1] = (uint8_t)(n >> 8);
  p[2] = (uint8_t)(n >> 16);
  p[3] = (uint8_t)(n >> 24);
}

static inline int k6_arc_valid(const k6_arc_frame_t *f) {
  unsigned i, same = 1;
  if (!f || (f->kind != K6_ARC_MOVE && f->kind != K6_ARC_ACK) ||
      !f->session || !f->turn || f->action < 1 || f->action > 3 ||
      !k6_arc_call_valid(f->sender) || !k6_arc_call_valid(f->receiver)) return 0;
  for (i = 0; i < 8; i++) if (f->sender[i] != f->receiver[i]) same = 0;
  return !same;
}

static inline int k6_arc_encode(uint8_t out[K6_ARC_FRAME_LEN], const k6_arc_frame_t *f) {
  unsigned i;
  uint16_t crc;
  if (!out || !k6_arc_valid(f)) return -1;
  out[0] = 'F'; out[1] = 'A'; out[2] = 1; out[3] = K6_ARC_GAME_NIM;
  out[4] = f->kind; out[5] = 0;
  k6_arc_write_u32(out+6, f->session);
  out[10] = (uint8_t)f->turn; out[11] = (uint8_t)(f->turn >> 8);
  for (i = 0; i < 8; i++) out[12+i] = f->sender[i], out[20+i] = f->receiver[i];
  k6_arc_write_u32(out+28, f->state_tag);
  out[32] = f->action;
  crc = k6_arc_crc16(out,33);
  out[33] = (uint8_t)crc; out[34] = (uint8_t)(crc >> 8);
  return 0;
}

static inline int k6_arc_decode(k6_arc_frame_t *f, const uint8_t *b, unsigned n) {
  unsigned i;
  k6_arc_frame_t temp;
  uint16_t crc;
  if (!f || !b || n != K6_ARC_FRAME_LEN || b[0] != 'F' || b[1] != 'A' ||
      b[2] != 1 || b[3] != K6_ARC_GAME_NIM ||
      (b[4] != K6_ARC_MOVE && b[4] != K6_ARC_ACK) || b[5]) return -1;
  crc = k6_arc_crc16(b,33);
  if (b[33] != (uint8_t)crc || b[34] != (uint8_t)(crc >> 8)) return -1;
  temp.kind = b[4];
  temp.session = k6_arc_read_u32(b+6);
  temp.turn = (uint16_t)(b[10] | ((uint16_t)b[11] << 8));
  for (i = 0; i < 8; i++) temp.sender[i] = b[12+i], temp.receiver[i] = b[20+i];
  temp.state_tag = k6_arc_read_u32(b+28);
  temp.action = b[32];
  if (!k6_arc_valid(&temp)) return -1;
  *f = temp;
  return 0;
}
#endif
