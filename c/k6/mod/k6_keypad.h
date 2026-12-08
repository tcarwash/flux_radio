/* Legacy K6 module GPIO adapter; NOT portable or safe on other targets.
 * Included by k6ui.h after ui_t and UI_FN. SPDX-License-Identifier: MIT */
#ifndef K6_MODULE_KEYPAD_H
#define K6_MODULE_KEYPAD_H
#define UI_GPIOB 0x48000400u
#define UI_GPIOC 0x48000800u
#define UI_GPIOF 0x48001400u
#define UI_ROWS_B ((1u << 0) | (1u << 4) | (1u << 9) | (1u << 10) | (1u << 11))

static const char UI_KEYS[24] = {0,   'A', 0,   'B', '7', '8', '#', '9', '4', '5', '0', '6',
                                 '1', '2', '*', '3', 'M', 'U', 'X', 'D', 'V', 'W', 0,   'N'};
static const uint8_t UI_ROWPIN[6] = {0xFF, 0, 4, 10, 11, 9};

UI_FN uint32_t ui_rd(uint32_t a) { return *(volatile uint32_t *)(uintptr_t)a; }
UI_FN void ui_wr(uint32_t a, uint32_t v) { *(volatile uint32_t *)(uintptr_t)a = v; }

/* the key held now (0: none); only on an image with the screen (key_poll: level 4) */
UI_FN int ui_scan(ui_t *u) {
  int ph, k = 0;
  if (!u->on || !u->api->key_poll()) return 0;
  for (ph = 0; ph < 6 && !k; ph++) {
    uint32_t c, col;
    ui_wr(UI_GPIOB + 0x18, UI_ROWS_B);
    if (ph) ui_wr(UI_GPIOB + 0x28, 1u << UI_ROWPIN[ph]);
    u->api->delay_us(5);
    c = ui_rd(UI_GPIOC + 0x10);
    if (!(c & (1u << 13))) col = 0;
    else if (!(c & (1u << 14))) col = 1;
    else if (!(ui_rd(UI_GPIOF + 0x10) & (1u << 6))) col = 2;
    else if (!(ui_rd(UI_GPIOB + 0x10) & (1u << 14))) col = 3;
    else continue;
    k = UI_KEYS[4 * ph + col];
  }
  ui_wr(UI_GPIOB + 0x18, UI_ROWS_B);
  return k;
}

#endif
