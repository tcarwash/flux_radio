/* flux_keys.c: keypad tables. Sources: c/k6/mod/k6ui.h (UI_KEYS, K6) and
   radios/uv21/bringup/board.h (KEY_NAMES, SIDE_NAMES, UV-21). SPDX-License-Identifier: MIT */
#include "flux_keys.h"
#include <string.h>
#include "flux_mod_v1.h"

/* K6 UI_KEYS[24], index 4*phase + col. 0 = no key. */
static const char K6_CHARS[24] = {
  0,   'A', 0,   'B',  '7', '8', '#', '9',
  '4', '5', '0', '6',  '1', '2', '*', '3',
  'M', 'U', 'X', 'D',  'V', 'W', 0,   'N'
};

static int char_to_key(char c) {
  if (c >= '0' && c <= '9') return FLUX_KEY_0 + (c - '0');
  switch (c) {
    case '*': return FLUX_KEY_STAR;
    case '#': return FLUX_KEY_POUND;
    case 'M': return FLUX_KEY_MENU;
    case 'X': return FLUX_KEY_EXIT;
    case 'U': return FLUX_KEY_UP;
    case 'D': return FLUX_KEY_DOWN;
    case 'V': return FLUX_KEY_VM;
    case 'W': return FLUX_KEY_AB;
    case 'N': return FLUX_KEY_BAND;
    case 'A': return FLUX_KEY_SIDE1;
    case 'B': return FLUX_KEY_SIDE2;
    default:  return -1;
  }
}

int flux_key_k6(uint8_t phase, uint8_t col) {
  if (phase > 5 || col > 3) return -1;
  char c = K6_CHARS[4 * phase + col];
  return c ? char_to_key(c) : -1;
}

/* UV-21 KEY_NAMES, index col * 4 + row. 0 = no key. */
static const char *UV21_NAMES[20] = {
  "VFO/MR", "CENTER", 0, "A/B",
  "1", "4", "UP", "7",
  "*", "0", "EXIT", "#",
  "2", "5", "DOWN", "8",
  "3", "6", "MENU", "9"
};

static int name_to_key(const char *n) {
  if (!n) return -1;
  if (n[0] >= '0' && n[0] <= '9' && n[1] == 0) return FLUX_KEY_0 + (n[0] - '0');
  if (n[0] == '*' && n[1] == 0) return FLUX_KEY_STAR;
  if (n[0] == '#' && n[1] == 0) return FLUX_KEY_POUND;
  if (!strcmp(n, "MENU")) return FLUX_KEY_MENU;
  if (!strcmp(n, "EXIT")) return FLUX_KEY_EXIT;
  if (!strcmp(n, "UP")) return FLUX_KEY_UP;
  if (!strcmp(n, "DOWN")) return FLUX_KEY_DOWN;
  if (!strcmp(n, "VFO/MR")) return FLUX_KEY_VM;
  if (!strcmp(n, "A/B")) return FLUX_KEY_AB;
  if (!strcmp(n, "CENTER")) return FLUX_KEY_SELECT; /* UV-21 select; no K6 equivalent */
  return -1;
}

int flux_key_uv21_matrix(uint8_t col, uint8_t row) {
  if (col > 4 || row > 3) return -1;
  const char *n = UV21_NAMES[col * 4 + row];
  return name_to_key(n);
}

/* SIDE_NAMES: row 1 = SIDE TOP, 2 = SIDE BOT, 3 = SIDE MID. Row 0 has none. */
int flux_key_uv21_side(uint8_t row) {
  switch (row) {
    case 1: return FLUX_KEY_SIDE1;
    case 2: return FLUX_KEY_SIDE2;
    case 3: return FLUX_KEY_SIDE3;
    default: return -1;
  }
}
