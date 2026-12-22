/* flux_keys.h: keypad matrix position to Flux v1 key id, per target.
 * Pure data and lookup; no register access. SPDX-License-Identifier: MIT */
#ifndef FLUX_KEYS_H
#define FLUX_KEYS_H
#include <stdint.h>

/* K6 (FD6818B): phase 0 is the side keys (no row driven); phases 1..5 drive one row low.
   Returns a FLUX_KEY_* id, or -1 for a position with no key. */
int flux_key_k6(uint8_t phase, uint8_t col);

/* UV-21 Pro: matrix bit = col * 4 + row (5 driven columns, 4 read rows); side keys
   come from the row they ground, row 1..3. Returns FLUX_KEY_* or -1. */
int flux_key_uv21_matrix(uint8_t col, uint8_t row);
int flux_key_uv21_side(uint8_t row);

#endif
