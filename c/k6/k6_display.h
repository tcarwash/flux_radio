/* Flux generic display capability & semantic color abstraction.
 * Keeps modules independent of 1-bit 128x64 vs RGB565 color TFT layouts.
 * Target-specific backends map semantic roles to 1bpp ink or RGB565 palettes.
 * SPDX-License-Identifier: MIT */
#ifndef K6_DISPLAY_H
#define K6_DISPLAY_H

#include <stdint.h>

#define K6_DISP_ABI_VERSION 1u

#define K6_DISP_FLAG_COLOR     (1u << 0)
#define K6_DISP_FLAG_DUAL_PANE (1u << 1)

typedef struct {
  uint16_t width;   /* physical pixels: 128 on K6, 160+ on color TFT */
  uint16_t height;  /* physical pixels: 64 on K6, 128+ on color TFT */
  uint8_t cols;     /* logical text columns (e.g., 21 on K6) */
  uint8_t rows;     /* logical text rows (e.g., 6 on K6) */
  uint8_t bpp;      /* 1 for 1bpp mono, 16 for RGB565 */
  uint8_t flags;    /* K6_DISP_FLAG_* */
} k6_disp_info_t;

enum {
  K6_COLOR_BG = 0,
  K6_COLOR_FG = 1,
  K6_COLOR_MUTED = 2,
  K6_COLOR_HEADER_BG = 3,
  K6_COLOR_HEADER_FG = 4,
  K6_COLOR_ACCENT = 5,
  K6_COLOR_RX_ACTIVE = 6,
  K6_COLOR_TX_ACTIVE = 7,
  K6_COLOR_WARN = 8,
  K6_COLOR_ERR = 9,
  K6_COLOR_ROLE_COUNT = 10
};

/* Pack 8-bit R,G,B into little-endian RGB565. */
#define K6_RGB565(r, g, b) \
  ((uint16_t)((((uint16_t)(r) & 0xF8u) << 8) | (((uint16_t)(g) & 0xFCu) << 3) | ((uint16_t)(b) >> 3)))

static inline k6_disp_info_t k6_disp_info_k6_mono(void) {
  k6_disp_info_t d = {128u, 64u, 21u, 6u, 1u, 0u};
  return d;
}

static inline k6_disp_info_t k6_disp_info_uv21_color(void) {
  k6_disp_info_t d = {128u, 160u, 21u, 16u, 16u, (uint8_t)(K6_DISP_FLAG_COLOR | K6_DISP_FLAG_DUAL_PANE)};
  return d;
}

/* Map a semantic color role to 1-bit ink (0 = background/paper, 1 = foreground/ink). */
static inline uint8_t k6_disp_role_to_1bpp(uint8_t role) {
  switch (role) {
    case K6_COLOR_BG:
    case K6_COLOR_HEADER_FG:
      return 0u;
    default:
      return 1u;
  }
}

/* Map a semantic color role to RGB565 using a caller-supplied 10-entry palette. */
static inline uint16_t k6_disp_role_to_rgb565(uint8_t role, const uint16_t palette[K6_COLOR_ROLE_COUNT]) {
  if (!palette || role >= K6_COLOR_ROLE_COUNT) {
    return (role == K6_COLOR_BG) ? 0x0000u : 0xFFFFu;
  }
  return palette[role];
}

/* Map an 8-bit waterfall intensity (0..255) to RGB565 heat-map (dark navy -> cyan -> lime -> amber -> red). */
static inline uint16_t k6_disp_wf_heat_rgb565(uint8_t intensity) {
  if (intensity < 64u) {
    return K6_RGB565(0u, (uint8_t)(intensity * 2u), (uint8_t)(32u + intensity * 3u));
  } else if (intensity < 128u) {
    uint8_t t = (uint8_t)(intensity - 64u);
    return K6_RGB565(0u, (uint8_t)(128u + t * 2u), (uint8_t)(224u - t * 2u));
  } else if (intensity < 192u) {
    uint8_t t = (uint8_t)(intensity - 128u);
    return K6_RGB565((uint8_t)(t * 4u), 255u, 64u);
  } else {
    uint8_t t = (uint8_t)(intensity - 192u);
    return K6_RGB565(255u, (uint8_t)(255u - t * 4u), 0u);
  }
}

#endif
