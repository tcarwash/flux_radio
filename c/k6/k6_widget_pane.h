/* Single-VFO optional secondary widget pane (presentation-level only).
 * Preserves VFO B state and host TX/RX ownership; reversible to K6_PANE_VFO_B.
 * Uses semantic color roles from k6_display.h for 1bpp and RGB565 targets.
 * SPDX-License-Identifier: MIT */
#ifndef K6_WIDGET_PANE_H
#define K6_WIDGET_PANE_H

#include <stdint.h>
#include "k6_display.h"

enum {
  K6_PANE_VFO_B = 0,
  K6_PANE_INBOX_TICKER = 1,
  K6_PANE_MINI_WF = 2,
  K6_PANE_MODEM_STATUS = 3,
  K6_PANE_MODE_COUNT = 4
};

typedef struct {
  uint8_t mode;          /* K6_PANE_* */
  uint8_t unread_count;
  uint8_t tx_active;
  uint8_t rx_active;
  int16_t peak_dbm;
  char sender[9];        /* NUL-terminated callsign or "" */
  char mode_name[12];    /* NUL-terminated active modem name or "" */
} k6wp_state_t;

static inline void k6wp_init(k6wp_state_t *s) {
  unsigned i;
  if (!s) return;
  s->mode = K6_PANE_VFO_B;
  s->unread_count = 0u;
  s->tx_active = 0u;
  s->rx_active = 0u;
  s->peak_dbm = -120;
  for (i = 0; i < sizeof(s->sender); i++) s->sender[i] = '\0';
  for (i = 0; i < sizeof(s->mode_name); i++) s->mode_name[i] = '\0';
}

static inline int k6wp_set_mode(k6wp_state_t *s, uint8_t mode) {
  if (!s || mode >= K6_PANE_MODE_COUNT) return -1;
  s->mode = mode;
  return 0;
}

static inline uint8_t k6wp_cycle(k6wp_state_t *s) {
  if (!s) return K6_PANE_VFO_B;
  s->mode = (uint8_t)((s->mode + 1u) % K6_PANE_MODE_COUNT);
  return s->mode;
}

static inline uint8_t k6wp_status_role(const k6wp_state_t *s) {
  if (!s) return K6_COLOR_FG;
  if (s->tx_active) return K6_COLOR_TX_ACTIVE;
  if (s->rx_active) return K6_COLOR_RX_ACTIVE;
  if (s->mode == K6_PANE_INBOX_TICKER && s->unread_count > 0u) return K6_COLOR_ACCENT;
  return K6_COLOR_FG;
}

#if defined(__clang__)
__attribute__((noinline))
#endif
static unsigned k6wp_append_str(char *dst, unsigned pos, unsigned cap, const char *src) {
  unsigned i = 0;
  if (!dst || !src || cap == 0) return pos;
  while (src[i] && pos + 1u < cap) {
    dst[pos++] = src[i++];
  }
  dst[pos] = '\0';
  return pos;
}

#if defined(__clang__)
__attribute__((noinline))
#endif
static unsigned k6wp_append_int(char *dst, unsigned pos, unsigned cap, int val) {
  char buf[12];
  unsigned n = 0;
  unsigned u;
  if (!dst || cap == 0) return pos;
  if (val < 0) {
    if (pos + 1u < cap) dst[pos++] = '-';
    u = (unsigned)(-val);
  } else {
    u = (unsigned)val;
  }
  do {
    buf[n++] = (char)('0' + (u % 10u));
    u /= 10u;
  } while (u > 0u && n < sizeof(buf));
  while (n > 0u && pos + 1u < cap) {
    dst[pos++] = buf[--n];
  }
  dst[pos] = '\0';
  return pos;
}

/* Render a bounded <=21-char summary line into out[out_cap].
 * Returns 0 if VFO B is active (caller draws normal VFO B), >0 for widget text. */
static inline int k6wp_format_line(const k6wp_state_t *s, char *out, unsigned out_cap) {
  unsigned pos = 0;
  if (!s || !out || out_cap < 2u) return -1;
  out[0] = '\0';
  if (s->mode == K6_PANE_VFO_B) return 0;
  if (s->mode == K6_PANE_INBOX_TICKER) {
    pos = k6wp_append_str(out, pos, out_cap, "INBOX ");
    pos = k6wp_append_int(out, pos, out_cap, (int)s->unread_count);
    pos = k6wp_append_str(out, pos, out_cap, " NEW");
    if (s->sender[0]) {
      pos = k6wp_append_str(out, pos, out_cap, " ");
      pos = k6wp_append_str(out, pos, out_cap, s->sender);
    }
    return (int)pos;
  }
  if (s->mode == K6_PANE_MINI_WF) {
    pos = k6wp_append_str(out, pos, out_cap, "WF PEAK ");
    pos = k6wp_append_int(out, pos, out_cap, (int)s->peak_dbm);
    pos = k6wp_append_str(out, pos, out_cap, " dBm");
    return (int)pos;
  }
  pos = k6wp_append_str(out, pos, out_cap, "MODEM ");
  pos = k6wp_append_str(out, pos, out_cap, s->mode_name[0] ? s->mode_name : "NONE");
  if (s->tx_active) pos = k6wp_append_str(out, pos, out_cap, " TX");
  else if (s->rx_active) pos = k6wp_append_str(out, pos, out_cap, " RX");
  return (int)pos;
}

#endif
