/* The Sotto slim encoder's tables, read from the module library: three data objects (tools/k6_sotto_module.py,
 * table_images) in slots 13 to 15, each 4 bytes of magic and up to SV_PART bytes of codebook, then deck.
 * SPDX-License-Identifier: MIT */
#ifndef SOTTO_VOICE_IO_H
#define SOTTO_VOICE_IO_H
#include <stdint.h>
#include "dv_live_slim_dct.h"

#define SV_LIB 0x110000u
#define SV_SLOT 13u
#define SV_PARTS 3u
#define SV_PART 12480u              /* whole 20-byte codebook vectors; the deck is all in the last part */
#define SV_DECK 30720u              /* the codebook's length */
#define SV_DECK_OFF (SV_DECK + 1296u)
#define SV_DECK_VEC (SV_DECK + 1622u)

typedef struct {
  const k6_api_t *api;
  uint32_t part[SV_PARTS];          /* where each part's tables start */
  unsigned fault;
} sotto_io_t;

static void sio_flash(sotto_io_t *c, uint32_t addr, void *buf, unsigned n) {
  if (c->api->fl_read(addr, buf, n)) c->fault = 1;
}

static void sio_read(sotto_io_t *c, unsigned off, void *buf, unsigned n) {
  const uint32_t *p = c->part;
  while (off >= SV_PART) off -= SV_PART, p++;
  sio_flash(c, *p + off, buf, n);
}

/* The library's directory has two copies, the one with the later generation counts (c/k6/user_store.c). The
 * firmware checked their sums when it loaded this module; the parts' own headers catch the rest. */
static int sio_init(sotto_io_t *c, const k6_api_t *api) {
  uint32_t h[5], dir = 0, gen = 0;
  unsigned i;
  c->api = api, c->fault = 0;
  for (i = 0; i < 2; i++) {
    sio_flash(c, SV_LIB + 4096u * i, h, 16);
    if (h[0] == 0x324c554bu && h[3] == ~h[1] && (!dir || (int32_t)(h[1] - gen) > 0)) dir = SV_LIB + 4096u * i, gen = h[1];
  }
  if (!dir) return -1;
  for (i = 0; i < SV_PARTS; i++) {
    uint32_t at;
    sio_flash(c, dir + 16u + 4u * (SV_SLOT + i), h, 4);
    at = SV_LIB + ((h[0] & 255u) + 2u) * 4096u;
    sio_flash(c, at, h, 20);
    if (h[0] != 0x014d364bu || h[4] != 0x3156534bu + (i << 24)) return -1;   /* K6M 1, KSV1 to KSV3 */
    c->part[i] = at + 20u;
  }
  return -(int)c->fault;
}

/* The encoder picks every index itself, from the tables: only a bad table can lead outside, and then the
 * read still stays in the flash. */
static const signed char *sio_cb(sotto_io_t *c, int s, int v, signed char *buf) {
  unsigned base = s < 2 ? (unsigned)s * 512u : 768u + (unsigned)(s - 1) * 256u;
  sio_read(c, (base + (unsigned)v) * 20u, buf, 20);
  return buf;
}
static unsigned sio_cellbase(int s) { return (unsigned)s * 64u; }
static const signed char *sio_cen(sotto_io_t *c, int s, int first, signed char *buf) {
  sio_read(c, SV_DECK + 16u + (sio_cellbase(s) + (unsigned)first) * 8u, buf, 128);
  return buf;
}
static int sio_cell(sotto_io_t *c, int s, int cell, int16_t *v) {
  uint16_t ab[2];
  unsigned n;
  sio_read(c, SV_DECK_OFF + 2u * (sio_cellbase(s) + (unsigned)s + (unsigned)cell), ab, 4);
  n = (unsigned)ab[1] - ab[0];
  if (n > 26u || ab[1] > 1280u) { c->fault = 1, v[0] = 0; return 1; }   /* the caller's buffer holds 26 */
  if (n) sio_read(c, SV_DECK_VEC + 2u * ab[0], v, 2u * n);
  return (int)n;
}
#define SLIM_CB_FETCH(s, v, buf) sio_cb(io, s, v, buf)
#define SLIM_IVF_CEN(s, f, buf) sio_cen(io, s, f, buf)
#define SLIM_IVF_CELL(s, c, v) sio_cell(io, s, c, v)
#endif
