/* fdv1_six_frame_probe: Issue #30 BOUNDED_TX finite six-frame probe.
   Dummy-loaded physical TX only, via the supervisor's one-shot manifest.
   Real session: three 64-byte RF packets (0xE2 BEGIN control, one 0xA9
   L64 voice packet carrying 4 known Sotto-1200 frames, 0xE2 END control),
   each sent as 33 FIFO words (32 whitened payload words + sacrificial
   0xA55A guard) at native 4800 baud on the audited register-driven FIFO
   path (fsk_guard33 register sequence). Level-24 fsk configured helper
   is NOT used: it supports only 1200/2400 baud, never native 4800.

   Safety contract (fail-closed, all paths):
   - fixed frequency FDV1_HZ (433500000) only; any other rx_hz -> refuse;
   - FIFO initial fill: all 99 payload words are staged into scratch
     BEFORE PA activation; past key-up no register write occurs except
     the guarded FIFO/config sequence, and the hot loop only polls ms/key
     and feeds the FIFO, then keys down on budget, key, or error;
   - PA ACTIVE: past key-up the hot loop never touches config staging:
     the FIFO rearm + send sequence runs only after key-up, and every
     exit dekeys the PA before restore;
   - finite TX: budget min(request, 1900 ms); the core keys down at
     expiry and on return, so the radio stops within 1900 ms even if the
     host disconnects;
   - restores packed slot/VFO via tune(home) and postflight-verifies
     rx_hz() before returning;
   - inert by default: compiled with FDV1_ARMED=1 only for the
     supervisor manifest build; otherwise k6_main reports the offline
     plan and returns 0 without keying.

   Build (supervisor manifest): clang with -DFDV1_ARMED=1, API level 3.
   Returns FDV1_EXPECTED_RESULT (99) on success, negative on any abort.
   SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"

#ifndef K6_NAME
#define K6_NAME "FDV1 6F"
#endif
K6_MODULE_NAME(K6_NAME);

#ifndef FDV1_HZ
#define FDV1_HZ 433500000u
#endif
#ifndef FDV1_MAX_MS
#define FDV1_MAX_MS 1900u
#endif
#ifndef FDV1_ARMED
#define FDV1_ARMED 0
#endif
#ifndef FDV1_TAG
#define FDV1_TAG 0x464456313330001Eu
#endif
#define FDV1_MSG_ID 30u
#define FDV1_VOICE_FRAMES 4u
#define FDV1_PACKETS 3u
#define FDV1_WORDS 33u
#define FDV1_EXPECTED_RESULT 99
#define FDV1_FRAME_TIMEOUT_MS 700u
#define FDV1_GAIN_CODE 21u
#define FDV1_BAUD_CODE 0xc194u

#define R_CHIP 0x00u
#define R_WORK 0x3fu
#define R_CONTROL 0x59u
#define R_PREAMBLE 0x58u
#define R_GAIN 0x70u
#define R_BAUD 0x72u
#define R_SYNC0 0x5au
#define R_SYNC1 0x5bu
#define R_SYNC2 0x5cu
#define R_LENGTH 0x5du
#define R_FIFO 0x5fu
#define R_CLEAR_IRQ 0x02u
#define R_STATUS 0x0cu
#define R_STATE 0x30u
#define R_RSSI 0x67u

/* Exact voice vector staged pre-PA (matches the bench vector). */
static const uint8_t FDV1_VOICE[24] = {
  0x11u, 0x22u, 0x33u, 0x44u, 0x55u, 0x66u,
  0x77u, 0x88u, 0x99u, 0xAAu, 0xBBu, 0xCCu,
  0x5Au, 0xA5u, 0x3Cu, 0xC3u, 0x0Fu, 0xF0u,
  0x01u, 0x23u, 0x45u, 0x67u, 0x89u, 0xABu
};

static const uint8_t FDV1_SEAL[4] = { 0x46u, 0x44u, 0x56u, 0x31u };

static char *put(char *p, const char *s) {
  while (*s) *p++ = *s++;
  return p;
}
static char *dec(char *p, uint32_t v) {
  char t[10];
  int n = 0;
  if (!v) return put(p, "0");
  while (v) { t[n++] = (char)('0' + v % 10); v /= 10; }
  while (n--) *p++ = t[n];
  return p;
}

static uint16_t crc16(const uint8_t *p, uint32_t n) {
  uint16_t c = 0xFFFFu;
  uint32_t i, b;
  for (i = 0; i < n; i++) {
    c ^= (uint16_t)((uint16_t)p[i] << 8);
    for (b = 0; b < 8u; b++)
      c = (uint16_t)((c & 0x8000u) ? ((c << 1) ^ 0x1021u) : (c << 1));
  }
  return c;
}

static uint8_t pn9_byte(uint32_t idx) {
  uint32_t s = 0x1FFu, k, j;
  uint8_t out = 0;
  for (k = 0; k <= idx; k++) {
    out = (uint8_t)(s & 0xFFu);
    for (j = 0; j < 8u; j++)
      s = (s >> 1) | ((((s ^ (s >> 5)) & 1u)) << 8);
  }
  return out;
}

/* Plain (pre-whitening) 64-byte payload for packet 0/1/2. */
static void build_plain(uint32_t which, uint8_t *p) {
  uint32_t i;
  uint16_t c;
  uint64_t tag;
  for (i = 0; i < 64u; i++) p[i] = 0;
  if (which == 1u) {
    /* 0xA9 L64 voice: header + 4 known frames + zero pads + reserved. */
    p[0] = 0xA9u; p[1] = FDV1_MSG_ID; p[2] = 0xC0u; p[3] = 0x00u;
    p[4] = 0x00u; p[5] = FDV1_VOICE_FRAMES;
    for (i = 0; i < 24u; i++) p[6u + i] = FDV1_VOICE[i];
  } else {
    /* 0xE2 BEGIN (which 0) / END (which 2) control. */
    tag = FDV1_TAG;
    p[0] = 0xE2u; p[1] = 0x01u;
    p[2] = (which == 0u) ? 1u : 2u; p[3] = 0u;
    for (i = 0; i < 8u; i++) p[4u + i] = (uint8_t)(tag >> (56u - 8u * i));
    p[12] = FDV1_MSG_ID;
    if (which == 2u) {
      p[13] = FDV1_MSG_ID; p[14] = FDV1_VOICE_FRAMES; p[15] = 1u;
    }
    for (i = 0; i < 4u; i++) p[16u + i] = FDV1_SEAL[i];
  }
  c = crc16(p, 62u);
  p[62] = (uint8_t)(c >> 8); p[63] = (uint8_t)(c & 0xFFu);
  for (i = 0; i < 64u; i++) p[i] ^= pn9_byte(i);
}

/* FIFO initial fill (pre-PA only): build the three whitened payloads and
   stage all 99 FIFO words (32 payload words + sacrificial guard each)
   into caller scratch while the PA is still off. Never called after
   PA activation. */
static int fifo_fill_pre_pa(uint16_t *fifo, uint32_t nwords) {
  uint32_t pk, i;
  uint8_t wire[64];
  if (!fifo || nwords < 99u) return -6;
  for (pk = 0; pk < FDV1_PACKETS; pk++) {
    build_plain(pk, wire);
    for (i = 0; i < 32u; i++)
      fifo[pk * 33u + i] =
        (uint16_t)(wire[2u * i] | ((uint16_t)wire[2u * i + 1u] << 8));
    fifo[pk * 33u + 32u] = 0xA55Au;
  }
  return 99;
}

static int wr(const k6_api_t *a, uint8_t r, uint16_t v) {
  return a->fd_write(r, v) == 0 ? 0 : -1;
}

static int send_packet(const k6_api_t *api, const uint16_t *words,
                       uint32_t t0, uint32_t budget) {
  uint32_t i, start;
  if (wr(api, R_CONTROL, 0x00f8u) != 0) return -13;
  if (wr(api, R_CLEAR_IRQ, 0u) != 0) return -13;
  if (wr(api, R_LENGTH, 0x4100u) != 0) return -13;
  if (wr(api, R_CONTROL, 0x80f8u) != 0) return -13;
  if (wr(api, R_CONTROL, 0x00f8u) != 0) return -13;
  for (i = 0; i < FDV1_WORDS; i++) {
    if (api->key_down && api->key_down()) return -4;
    if ((uint32_t)(api->ms() - t0) >= budget) return -9;
    if (wr(api, R_FIFO, words[i]) != 0) return -13;
  }
  if (wr(api, R_CONTROL, 0x08f8u) != 0) return -13;
  start = api->ms();
  for (;;) {
    if (api->key_down && api->key_down()) return -4;
    if ((uint32_t)(api->ms() - start) > FDV1_FRAME_TIMEOUT_MS) return -14;
    if (api->fd_read(R_STATUS) & 1u) return (int)FDV1_WORDS;
    if ((uint32_t)(api->ms() - t0) >= budget) return -9;
    api->delay_us(5000u);
  }
}

int k6_main(const k6_api_t *api) {
  char line[64], *p;
  uint32_t home;
  if (api->level < 3) {
    api->say("fdv1 sixframe refused: need level 3");
    return -1; /* fail-closed: no TX API */
  }
  home = api->rx_hz();
  p = put(line, "fdv1 sixframe home ");
  p = dec(p, home);
  *p = 0;
  api->say(line);
  if (home != FDV1_HZ) {
    api->say("fdv1 sixframe refused: not on 433500000");
    return -2; /* fail-closed: fixed frequency only */
  }
#if !FDV1_ARMED
  api->say("fdv1 sixframe inert: BEGIN+4+END plan only");
  return 0; /* inert by default: never keys unless armed build */
#else
  /* FIFO initial fill happens here, before any key-up. */
  uint32_t t0, budget, nwords;
  uint16_t *fifo;
  uint16_t snapshot[9];
  uint32_t pk;
  int rc = 0, sent = 0, keyed = 0, restored = 0;
  fifo = 0;
  nwords = 0;
  if (api->scratch) {
    fifo = (uint16_t *)api->scratch(&nwords);
    if (fifo_fill_pre_pa(fifo, nwords) != 99) {
      api->say("fdv1 sixframe refused: no scratch for fifo");
      return -6; /* pre-PA failure: PA never activated */
    }
  } else {
    api->say("fdv1 sixframe refused: no scratch api");
    return -6;
  }
  if (api->fd_read(R_CHIP) != 0x4829u) {
    api->say("fdv1 sixframe refused: wrong chip");
    return -6;
  }
  if ((api->fd_read(R_STATE) & 2u) || (api->key_down && api->key_down())) {
    api->say("fdv1 sixframe refused: busy or key held");
    return -2;
  }
  budget = FDV1_MAX_MS; /* firmware cap: never above 1900 ms */
  if (budget > 1900u) budget = 1900u;
  rc = api->tx_on(budget);
  if (rc) {
    api->say("fdv1 sixframe refused: tx_on refused");
    return -3; /* fail-closed early return, PA never came up */
  }
  keyed = 1;
  if (api->tx_pa(0) != 0) { rc = -4; goto cleanup; }
  snapshot[0] = api->fd_read(R_WORK);
  snapshot[1] = api->fd_read(R_CONTROL);
  snapshot[2] = api->fd_read(R_PREAMBLE);
  snapshot[3] = api->fd_read(R_GAIN);
  snapshot[4] = api->fd_read(R_BAUD);
  snapshot[5] = api->fd_read(R_SYNC0);
  snapshot[6] = api->fd_read(R_SYNC1);
  snapshot[7] = api->fd_read(R_SYNC2);
  snapshot[8] = api->fd_read(R_LENGTH);
  if ((snapshot[0] & 0xa000u) || (snapshot[1] & 0x0800u)) {
    rc = -8; goto cleanup;
  }
  restored = 1;
  if (wr(api, R_CONTROL, 0x00f8u) != 0) { rc = -13; goto cleanup; }
  if (wr(api, R_CLEAR_IRQ, 0u) != 0) { rc = -13; goto cleanup; }
  if (wr(api, R_WORK, 0x8000u) != 0) { rc = -13; goto cleanup; }
  if (wr(api, R_PREAMBLE, 0x00e1u) != 0) { rc = -13; goto cleanup; }
  if (wr(api, R_GAIN, (uint16_t)(0x0080u | FDV1_GAIN_CODE)) != 0) {
    rc = -13; goto cleanup;
  }
  if (wr(api, R_BAUD, FDV1_BAUD_CODE) != 0) { rc = -13; goto cleanup; }
  if (wr(api, R_SYNC0, 0x076bu) != 0) { rc = -13; goto cleanup; }
  if (wr(api, R_SYNC1, 0x3e36u) != 0) { rc = -13; goto cleanup; }
  if (wr(api, R_SYNC2, 0x5625u) != 0) { rc = -13; goto cleanup; }
  if (wr(api, R_LENGTH, 0x4100u) != 0) { rc = -13; goto cleanup; }
  if (api->tx_pa(1) != 0) { rc = -4; goto cleanup; }
  /* PA ACTIVE: from here until tx_off, poll ms/key and feed the guarded
     FIFO send API only. No register write past this point except the
     per-packet FIFO rearm sequence above. */
  t0 = api->ms();
  for (pk = 0; pk < FDV1_PACKETS; pk++) {
    rc = send_packet(api, fifo + pk * 33u, t0, budget);
    if (rc != (int)FDV1_WORDS) goto cleanup;
    sent += rc;
  }
  rc = 0;
cleanup:
  if (keyed) {
    (void)api->tx_pa(0);
    if (restored) {
      if (wr(api, R_CONTROL, 0x00f8u) != 0 ||
          wr(api, R_WORK, 0u) != 0 ||
          wr(api, R_CLEAR_IRQ, 0u) != 0) rc = -15;
      if (wr(api, R_WORK, snapshot[0]) != 0) rc = -15;
      if (wr(api, R_CONTROL, snapshot[1]) != 0) rc = -15;
      if (wr(api, R_PREAMBLE, snapshot[2]) != 0) rc = -15;
      if (wr(api, R_GAIN, snapshot[3]) != 0) rc = -15;
      if (wr(api, R_BAUD, snapshot[4]) != 0) rc = -15;
      if (wr(api, R_SYNC0, snapshot[5]) != 0) rc = -15;
      if (wr(api, R_SYNC1, snapshot[6]) != 0) rc = -15;
      if (wr(api, R_SYNC2, snapshot[7]) != 0) rc = -15;
      if (wr(api, R_LENGTH, snapshot[8]) != 0) rc = -15;
    }
    api->tx_off(); /* timed cleanup on every way out */
  }
  api->tune(home, 0); /* complete packed slot/VFO restore */
  if (api->rx_hz() != home) {
    api->say("fdv1 sixframe postflight FAILED");
    return -5; /* explicit postflight verification */
  }
  p = put(line, "fdv1 sixframe done sent ");
  p = dec(p, (uint32_t)sent);
  p = put(p, " ms ");
  p = dec(p, api->ms() - t0);
  *p = 0;
  api->say(line);
  if (rc) return rc;
  return sent == 99 ? 99 : 0;
#endif
}
