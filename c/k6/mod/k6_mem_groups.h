/* On-radio Memory Categories (K6CG v1) zero-heap C99 codec & selector.
 * Binary parity with sim/k6emu/memory_groups.py.
 * Validates whole-body CRC32 and per-slot 32-byte record fingerprints.
 * SPDX-License-Identifier: MIT */
#ifndef K6_MEM_GROUPS_H
#define K6_MEM_GROUPS_H

#include <stdint.h>

#define K6MG_MAGIC_0 'K'
#define K6MG_MAGIC_1 '6'
#define K6MG_MAGIC_2 'C'
#define K6MG_MAGIC_3 'G'
#define K6MG_VERSION 1u
#define K6MG_HEADER_BYTES 12u
#define K6MG_ENTRY_BYTES 7u
#define K6MG_MAX_GROUPS 32u
#define K6MG_MAX_SLOTS 1000u
#define K6MG_MAX_NAME 12u
#define K6MG_MAX_BLOB_BYTES 16384u

static inline uint32_t k6mg_le32(const uint8_t *p) {
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
         ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static inline uint16_t k6mg_le16(const uint8_t *p) {
  return (uint16_t)((uint16_t)p[0] | ((uint16_t)p[1] << 8));
}

static inline uint32_t k6mg_crc32(const uint8_t *data, unsigned len) {
  uint32_t crc = 0xFFFFFFFFu;
  unsigned i, b;
  for (i = 0; i < len; i++) {
    crc ^= data[i];
    for (b = 0; b < 8u; b++) {
      uint32_t mask = (uint32_t)(-(int32_t)(crc & 1u));
      crc = (crc >> 1) ^ (0xEDB88320u & mask);
    }
  }
  return ~crc;
}

/* Validate K6CG v1 header, CRC32, group names, and entry table bounds.
 * On success, writes *ng_out, *nm_out, and *entries_off_out (offset in blob).
 * Returns 0 on success, -1 on invalid/corrupt blob. */
static inline int k6mg_validate_blob(const uint8_t *blob, unsigned len,
                                     unsigned *ng_out, unsigned *nm_out,
                                     unsigned *entries_off_out) {
  unsigned ng, nm, pos, i;
  uint32_t expected_crc;

  if (!blob || len < K6MG_HEADER_BYTES || len > K6MG_MAX_BLOB_BYTES) return -1;
  if (blob[0] != K6MG_MAGIC_0 || blob[1] != K6MG_MAGIC_1 ||
      blob[2] != K6MG_MAGIC_2 || blob[3] != K6MG_MAGIC_3) return -1;
  if (blob[4] != K6MG_VERSION) return -1;
  ng = blob[5];
  nm = k6mg_le16(blob + 6);
  if (ng > K6MG_MAX_GROUPS || nm > K6MG_MAX_SLOTS) return -1;

  expected_crc = k6mg_le32(blob + 8);
  if (k6mg_crc32(blob + K6MG_HEADER_BYTES, len - K6MG_HEADER_BYTES) != expected_crc)
    return -1;

  pos = K6MG_HEADER_BYTES;
  for (i = 0; i < ng; i++) {
    unsigned nlen;
    if (pos >= len) return -1;
    nlen = blob[pos++];
    if (nlen == 0 || nlen > K6MG_MAX_NAME || pos + nlen > len) return -1;
    pos += nlen;
  }

  if (pos + nm * K6MG_ENTRY_BYTES != len) return -1;
  if (ng_out) *ng_out = ng;
  if (nm_out) *nm_out = nm;
  if (entries_off_out) *entries_off_out = pos;
  return 0;
}

/* Copy 1-based group_id name into out[out_cap] (NUL-terminated). Returns length or -1. */
static inline int k6mg_group_name(const uint8_t *blob, unsigned len,
                                  unsigned group_id, char *out, unsigned out_cap) {
  unsigned ng, nm, off, pos, i;
  if (!out || out_cap == 0 || group_id == 0) return -1;
  if (k6mg_validate_blob(blob, len, &ng, &nm, &off) != 0) return -1;
  if (group_id > ng) return -1;
  pos = K6MG_HEADER_BYTES;
  for (i = 1u; i <= ng; i++) {
    unsigned nlen = blob[pos++];
    if (i == group_id) {
      unsigned copy_len = (nlen < out_cap - 1u) ? nlen : (out_cap - 1u);
      unsigned j;
      for (j = 0; j < copy_len; j++) out[j] = (char)blob[pos + j];
      out[copy_len] = '\0';
      return (int)copy_len;
    }
    pos += nlen;
  }
  return -1;
}

/* Look up group_id (1..ng) for a slot, verifying its 32-byte record CRC32.
 * Returns 0 if unassigned, invalid, or fingerprint mismatch (fail closed). */
static inline unsigned k6mg_slot_group(const uint8_t *blob, unsigned len,
                                       uint16_t slot, uint32_t record_crc32) {
  unsigned ng, nm, off, lo, hi;
  if (slot >= K6MG_MAX_SLOTS) return 0u;
  if (k6mg_validate_blob(blob, len, &ng, &nm, &off) != 0) return 0u;
  lo = 0u;
  hi = nm;
  while (lo < hi) {
    unsigned mid = lo + (hi - lo) / 2u;
    const uint8_t *e = blob + off + mid * K6MG_ENTRY_BYTES;
    uint16_t eslot = k6mg_le16(e);
    if (eslot == slot) {
      uint8_t gid = e[2];
      uint32_t ecrc = k6mg_le32(e + 3);
      if (gid >= 1u && gid <= ng && ecrc == record_crc32) return (unsigned)gid;
      return 0u;
    }
    if (eslot < slot) lo = mid + 1u;
    else hi = mid;
  }
  return 0u;
}

/* Find next/prev slot in group_id (1..ng), wrapping around.
 * direction >= 0 searches forward; direction < 0 searches backward.
 * Returns slot (0..999) or -1 if none match. */
static inline int k6mg_step_in_group(const uint8_t *blob, unsigned len,
                                     unsigned group_id, int current_slot,
                                     int direction,
                                     uint32_t (*slot_crc_fn)(uint16_t slot, void *ctx),
                                     void *ctx) {
  unsigned ng, nm, off, i;
  int best = -1;
  int wrap = -1;
  if (!slot_crc_fn || group_id == 0) return -1;
  if (k6mg_validate_blob(blob, len, &ng, &nm, &off) != 0) return -1;
  if (group_id > ng) return -1;

  for (i = 0; i < nm; i++) {
    const uint8_t *e = blob + off + i * K6MG_ENTRY_BYTES;
    uint16_t slot = k6mg_le16(e);
    uint8_t gid = e[2];
    uint32_t ecrc = k6mg_le32(e + 3);
    if (gid != group_id || slot >= K6MG_MAX_SLOTS) continue;
    if (slot_crc_fn(slot, ctx) != ecrc) continue;
    if (direction >= 0) {
      if (wrap < 0) wrap = (int)slot;
      if ((int)slot > current_slot && best < 0) best = (int)slot;
    } else {
      wrap = (int)slot;
      if ((int)slot < current_slot) best = (int)slot;
    }
  }
  return (best >= 0) ? best : wrap;
}

#endif
