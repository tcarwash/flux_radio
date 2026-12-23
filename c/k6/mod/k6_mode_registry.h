/* k6_mode_registry: read-only installed-provider discovery (API 26).
   Host-testable pure C (no k6_api use): the matcher below decides, from a
   slot's header fields alone (kl_info), which mode ID an installed library
   image advertises. Only explicitly validated identities enumerate: the
   canonical SOTTO TEST module (voice only, ID 0x0100, no payload) and, with
   an explicit opt-in, the experimental SOTTO RFTEST fixture (ID 0x0101).
   Any other name, any non-library flag, or a level outside the running API
   yields 0 (no entry): nothing is guessed from a name, and no packet TX or
   voice TX capability is ever asserted here. No code is loaded or run.
   SPDX-License-Identifier: MIT */
#ifndef K6_MODE_REGISTRY_H
#define K6_MODE_REGISTRY_H
#include <stdint.h>
#include "../k6_lib.h"

#define K6MODE_FN static __attribute__((unused))

/* Byte-exact 12-byte name compare. kl_info NUL-pads short names, and the
   C info.name array is signed char, so compare as unsigned bytes. */
K6MODE_FN int k6mode_name_is(const char name[12], const char want[12]) {
  unsigned i;
  for (i = 0; i < 12; i++)
    if ((unsigned char)name[i] != (unsigned char)want[i])
      return 0;
  return 1;
}

/* Which mode ID slot (flags, level, name from kl_info) advertises, or 0 for
   none. flags must be exactly KM_F_LIB (a runnable kept module, not a page,
   deck, resident or theme envelope); level must lie inside the running API
   (1..api_level). rftest_opt_in admits the experimental fixture; without it
   only the canonical SOTTO TEST voice provider enumerates. */
K6MODE_FN uint16_t k6mode_match(uint8_t flags, uint8_t level, uint8_t api_level,
                                const char name[12], int rftest_opt_in) {
  static const char sotto_test[12] = "SOTTO TEST";
  static const char sotto_rftest[12] = "SOTTO RFTEST";
  static const char sotto[12] = "SOTTO";
  static const char ssb_usb[12] = "SSB USB";
  if (flags != KM_F_LIB || level == 0 || level > api_level)
    return 0;
  if (k6mode_name_is(name, sotto_test))
    return (uint16_t)K6_MODE_SOTTO_TEST;
  if (k6mode_name_is(name, sotto))
    return (uint16_t)K6_MODE_SOTTO;
  if (level == 7 && k6mode_name_is(name, ssb_usb))
    return (uint16_t)K6_MODE_SSB_USB;
  if (rftest_opt_in && k6mode_name_is(name, sotto_rftest))
    return (uint16_t)K6_MODE_SOTTO_RFTEST;
  return 0;
}

/* Table-driven packet-provider descriptors for the level-27+ dispatcher.
   Each entry binds an exact 12-byte NUL-padded kl_info name to a stable
   mode_id, capability mask, and maximum packet payload. */
typedef struct {
  uint16_t mode_id;
  uint8_t flags;
  uint16_t max_payload;
  char name[12];
} k6mode_packet_desc_t;

static const k6mode_packet_desc_t k6mode_packet_table[] = {
  { (uint16_t)K6_MODE_LOOPBACK_EMU,
    (uint8_t)(K6_MODE_PACKET_TX | K6_MODE_PACKET_RX), 128u, "LOOPBACK-EMU" },
  { (uint16_t)K6_MODE_FSK_1200,
    (uint8_t)(K6_MODE_PACKET_TX | K6_MODE_PACKET_RX), 128u, "FLUX-MODEMS" },
  { (uint16_t)K6_MODE_FSK_1200,
    (uint8_t)(K6_MODE_PACKET_TX | K6_MODE_PACKET_RX), 128u, "FSK-1200" },
  { (uint16_t)K6_MODE_PIGFSK,
    (uint8_t)(K6_MODE_PACKET_TX | K6_MODE_PACKET_RX), 128u, "PIGFSK" },
  { (uint16_t)K6_MODE_MFSK_16,
    (uint8_t)(K6_MODE_PACKET_TX | K6_MODE_PACKET_RX), 128u, "MFSK-16" },
  { (uint16_t)K6_MODE_ARCADE_NIM,
    (uint8_t)(K6_MODE_PACKET_TX | K6_MODE_PACKET_RX), 64u, "ARCADE-NIM" },
};

/* Packet-provider identity for the level-27+ mailbox dispatcher. Returns the
   mode_id only for an exact 12-byte kl_info name match in k6mode_packet_table
   whose level lies inside the running API (which must be >= 27).
   SOTTO voice entries never match here. */
K6MODE_FN uint16_t k6mode_match_packet(uint8_t flags, uint8_t level,
                                       uint8_t api_level, const char name[12]) {
  unsigned i;
  unsigned n = (unsigned)(sizeof k6mode_packet_table / sizeof k6mode_packet_table[0]);
  if (api_level < 27)
    return 0;
  if (flags != KM_F_LIB || level == 0 || level > api_level)
    return 0;
  for (i = 0; i < n; i++) {
    if (k6mode_name_is(name, k6mode_packet_table[i].name))
      return k6mode_packet_table[i].mode_id;
  }
  return 0;
}

/* Explicit signed capability record for a validated provider identity. The
   host loads the image with kl_load_action(slot, ..., 35), which checks the
   SipHash tag and the K6_ACTION registration; only afterwards does this
   table say what the identity may carry. Returns 1 with *flags_out
   (K6_MODE_* capability bits) and *max_out (largest TX payload), else 0 for
   unknown identities. SOTTO TEST / RFTEST report VOICE only with zero
   packet MTU: can_tx and the mailbox claim both refuse them, so a
   voice-only provider can never be dispatched for packet data. */
K6MODE_FN int k6mode_provider_caps(uint16_t id, uint8_t *flags_out,
                                   uint16_t *max_out) {
  unsigned i;
  unsigned n = (unsigned)(sizeof k6mode_packet_table / sizeof k6mode_packet_table[0]);
  if (!flags_out || !max_out)
    return 0;
  for (i = 0; i < n; i++) {
    if (k6mode_packet_table[i].mode_id == id) {
      *flags_out = k6mode_packet_table[i].flags;
      *max_out = k6mode_packet_table[i].max_payload;
      return 1;
    }
  }
  if (id == (uint16_t)K6_MODE_SOTTO_TEST ||
      id == (uint16_t)K6_MODE_SOTTO_RFTEST ||
      id == (uint16_t)K6_MODE_SOTTO ||
      id == (uint16_t)K6_MODE_SSB_USB) {
    *flags_out = (uint8_t)K6_MODE_VOICE;
    *max_out = 0;
    return 1;
  }
  return 0;
}

/* 1 when this validated identity may carry a TX payload of len bytes, else
   0. Voice-only (no TX bit), unknown, or over-MTU providers refuse. */
K6MODE_FN int k6mode_can_tx(uint16_t id, unsigned len) {
  uint8_t flags = 0;
  uint16_t maxp = 0;
  if (!k6mode_provider_caps(id, &flags, &maxp))
    return 0;
  if (!(flags & (uint8_t)K6_MODE_PACKET_TX))
    return 0;
  if (len == 0 || len > maxp)
    return 0;
  return 1;
}

#endif
