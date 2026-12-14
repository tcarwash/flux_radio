/* Host-owned decoded modem RX -> Native Inbox bridge.
 * Parses verified AX.25 UI (APRS-1200) sender callsigns and sanitizes
 * max-24-byte ASCII previews before forwarding through k6ss_host_rx.
 * Binary/unknown packets still enter the RX ring without inventing
 * Inbox rows or system/error provenance. SPDX-License-Identifier: MIT */
#ifndef K6_RX_INBOX_BRIDGE_H
#define K6_RX_INBOX_BRIDGE_H

#include "k6_shared_host_events.h"

#ifndef K6_MODE_ID_APRS_1200
#define K6_MODE_ID_APRS_1200 1u
#endif

K6MB_FN int k6rx_is_alnum_upper(uint8_t c) {
  return (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9');
}

/* Sanitize raw payload bytes into a printable ASCII preview (<= K6SN_TEXT_MAX).
 * Collapses control/whitespace runs to single spaces and trims ends.
 * Returns 0 if no printable non-space ASCII characters exist. */
K6MB_FN unsigned k6rx_sanitize_preview(const uint8_t *src, unsigned src_len,
                                       uint8_t out[K6SN_TEXT_MAX]) {
  unsigned i, n = 0;
  int pending_space = 0;
  int has_nonspace = 0;
  if (!src || !out || src_len == 0) return 0;
  for (i = 0; i < src_len && n < K6SN_TEXT_MAX; i++) {
    uint8_t c = src[i];
    if (c >= 0x21u && c <= 0x7Eu) {
      if (pending_space && n > 0 && n < K6SN_TEXT_MAX) {
        out[n++] = ' ';
        if (n >= K6SN_TEXT_MAX) break;
      }
      pending_space = 0;
      out[n++] = c;
      has_nonspace = 1;
    } else if (c == ' ' || c == '\t' || c == '\r' || c == '\n') {
      if (n > 0) pending_space = 1;
    } else {
      /* Reject non-ASCII / control bytes from creating a deceptive preview. */
      return 0;
    }
  }
  return has_nonspace ? n : 0;
}

/* Extract source callsign (up to 8 chars, NUL-padded) and info slice from an
 * AX.25 UI frame (ctrl=0x03, pid=0xF0). Returns 0 on success, -1 otherwise. */
K6MB_FN int k6rx_extract_ax25_aprs(const uint8_t *frame, unsigned len,
                                   uint8_t callsign_out[8],
                                   const uint8_t **info_out,
                                   unsigned *info_len_out) {
  unsigned pos = 0;
  unsigned addr_count = 0;
  unsigned call_len = 0;
  unsigned i;
  int end_of_addrs = 0;

  if (!frame || !callsign_out || !info_out || !info_len_out) return -1;
  if (len < 16u) return -1;
  for (i = 0; i < 8u; i++) callsign_out[i] = 0;

  while (pos + 7u <= len && addr_count < 10u) {
    uint8_t last_byte = frame[pos + 6u];
    addr_count++;
    pos += 7u;
    if (last_byte & 0x01u) {
      end_of_addrs = 1;
      break;
    }
  }
  if (!end_of_addrs || addr_count < 2u || pos + 2u > len) return -1;

  /* Control = 0x03 (UI), PID = 0xF0 (no layer 3) */
  if (frame[pos] != 0x03u || frame[pos + 1u] != 0xF0u) return -1;
  pos += 2u;

  /* Source address is the 2nd 7-byte address field (bytes 7..13). */
  for (i = 0; i < 6u; i++) {
    uint8_t ch = (uint8_t)((frame[7u + i] >> 1) & 0x7Fu);
    if (ch == ' ') break;
    if (!k6rx_is_alnum_upper(ch)) return -1;
    callsign_out[call_len++] = ch;
  }
  if (call_len == 0) return -1;

  *info_out = frame + pos;
  *info_len_out = len - pos;
  return 0;
}

/* Forward a decoded packet from an accepted provider into k6ss_host_rx.
 * Decoded APRS-1200 UI frames with valid ASCII info populate the Inbox;
 * binary/unknown-mode frames enter the RX ring without Inbox rows. */
K6MB_FN int k6rx_bridge_packet(k6ss_bus_t *s, uint32_t now_ms, uint16_t mode_id,
                               const uint8_t *frame, unsigned len,
                               uint32_t *generation, int *notice_rc) {
  if (!s) return K6MB_E_MALFORMED;
  if (mode_id == K6_MODE_ID_APRS_1200) {
    uint8_t callsign[8];
    const uint8_t *info = 0;
    unsigned info_len = 0;
    if (k6rx_extract_ax25_aprs(frame, len, callsign, &info, &info_len) == 0) {
      uint8_t preview[K6SN_TEXT_MAX];
      unsigned plen = k6rx_sanitize_preview(info, info_len, preview);
      if (plen > 0u) {
        const uint8_t *cs = k6sn_call_valid(callsign) ? callsign : 0;
        return k6ss_host_rx(s, now_ms, mode_id, frame, len, cs,
                            preview, plen, generation, notice_rc);
      }
    }
  }
  return k6ss_host_rx(s, now_ms, mode_id, frame, len, 0, 0, 0,
                      generation, notice_rc);
}

#endif
