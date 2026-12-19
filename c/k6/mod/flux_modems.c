/* FLUX-MODEMS: multi-mode packet provider + unified sample_service module.
 * Packs FSK-1200 and MFSK-16 constant-envelope digital sub-modes into one
 * API27 K6_ACTION(35) provider ("FLUX-MODEMS", mode ID 0x0201).
 * Uses portable c/common/sample_service + sample_targets in module scratch
 * (no writable statics, no heap, PIC-clean).
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 27
#define K6_MODULE_OPT z
#include "../k6_mod.h"
#include "../../common/sample_service.c"
#include "../../common/sample_targets.c"

K6_MODULE_NAME("FLUX-MODEMS");
K6_ACTION(K6_ACTION_PACKET_PROVIDER);

void __aeabi_memcpy(void *d, const void *s, unsigned n) {
  volatile unsigned char *dp = (volatile unsigned char *)d;
  const unsigned char *sp = (const unsigned char *)s;
  while (n--)
    *dp++ = *sp++;
}

void __aeabi_memclr4(void *p, unsigned n) {
  volatile unsigned char *q = (volatile unsigned char *)p;
  while (n--)
    *q++ = 0;
}

#define FM_SUBMODE_FSK1200 1u
#define FM_SUBMODE_MFSK16  2u
#define FM_SUBMODE_PIGFSK  3u
#define FM_SAMPLE_SLOTS    4u
#define FM_SAMPLE_FRAMES   16u

/* All state lives in module scratch (never .data/.bss). */
typedef struct {
  uint8_t tx_buf[K6MB_MAX_PAYLOAD];
  uint8_t air_buf[160];
  uint8_t settings[KM_SETTINGS_BYTES];
  int16_t pcm_ring[FM_SAMPLE_SLOTS * FM_SAMPLE_FRAMES];
  int16_t pcm_out[FM_SAMPLE_FRAMES];
  fss_service svc;
} fm_scratch_t;

static void fm_zero(void *dst, unsigned n) {
  uint8_t *p = (uint8_t *)dst;
  unsigned i;
  for (i = 0; i < n; i++)
    p[i] = 0;
}

static uint8_t fm_detect_target(const k6_api_t *api, uint16_t *chip_out) {
  uint16_t chip = api->fd_read(0);
  if (chip_out)
    *chip_out = chip;
  if (chip == (uint16_t)FST_CHIP_FD6818B)
    return (uint8_t)FST_K6_FD6818B;
  if (chip == (uint16_t)FST_CHIP_FD6818)
    return (uint8_t)FST_K6_ORANGE_FD6818;
  return 0;
}

/* Verify unified sample_service + target admission inside module scratch. */
static int fm_probe_sample_service(const k6_api_t *api, fm_scratch_t *sc) {
  uint16_t chip = 0;
  uint8_t board = fm_detect_target(api, &chip);
  fst_request req;
  fst_descriptor desc;
  fss_config cfg;
  fss_block blk;
  uint32_t lease = 0;
  unsigned i;

  if (board == 0)
    return -10;
  fm_zero(&req, (unsigned)sizeof req);
  req.board = board;
  req.observed_chip = chip;
  req.source = (uint8_t)FST_GP0_IF;
  req.backend_installed = 1;
  req.runtime_qualified = 1;
  if (fst_admit(&req, &desc) != FST_OK)
    return -11;

  fm_zero(&sc->svc, (unsigned)sizeof sc->svc);
  cfg.rate_hz = 8000u;
  cfg.frames = (uint16_t)FM_SAMPLE_FRAMES;
  cfg.format = (uint8_t)FSS_PCM16;
  cfg.source = (uint8_t)FST_GP0_IF;
  if (fss_start(&sc->svc, 1u, &cfg, sc->pcm_ring,
                (size_t)(FM_SAMPLE_SLOTS * FM_SAMPLE_FRAMES),
                (uint8_t)FM_SAMPLE_SLOTS, &lease) != FSS_OK)
    return -12;

  for (i = 0; i < FM_SAMPLE_FRAMES; i++)
    sc->pcm_out[i] = (int16_t)((int)i * 64);
  if (fss_push(&sc->svc, lease, 0u, sc->pcm_out, (uint16_t)FM_SAMPLE_FRAMES) != FSS_OK)
    return -13;
  fm_zero(sc->pcm_out, (unsigned)sizeof sc->pcm_out);
  if (fss_read(&sc->svc, lease, &blk, sc->pcm_out, (size_t)FM_SAMPLE_FRAMES) != FSS_OK)
    return -14;
  if (blk.frames != (uint16_t)FM_SAMPLE_FRAMES || sc->pcm_out[3] != (int16_t)(3 * 64))
    return -15;
  if (fss_stop(&sc->svc, lease) != FSS_OK)
    return -16;
  return 0;
}

static uint16_t fm_crc16(const uint8_t *p, unsigned n) {
  uint16_t crc = 0xFFFFu;
  unsigned i, b;
  for (i = 0; i < n; i++) {
    crc ^= (uint16_t)p[i] << 8;
    for (b = 0; b < 8; b++)
      crc = (crc & 0x8000u) ? (uint16_t)((crc << 1) ^ 0x1021u) : (uint16_t)(crc << 1);
  }
  return crc;
}

static unsigned fm_encode_air(uint8_t submode, const uint8_t *payload,
                              unsigned plen, uint8_t *out, unsigned cap) {
  uint16_t crc;
  unsigned i;
  if (plen + 6u > cap)
    return 0;
  out[0] = 0x55u;
  out[1] = 0x7Eu;
  out[2] = submode;
  out[3] = (uint8_t)plen;
  for (i = 0; i < plen; i++)
    out[4u + i] = payload[i];
  crc = fm_crc16(out + 2u, plen + 2u);
  out[4u + plen] = (uint8_t)(crc >> 8);
  out[5u + plen] = (uint8_t)(crc & 0xFFu);
  return plen + 6u;
}

static int fm_ham_hz(uint32_t hz) {
  return (hz >= 144100000u && hz <= 147900000u) ||
         (hz >= 420100000u && hz <= 449900000u);
}

static int fm_try_rf_tx(const k6_api_t *api, fm_scratch_t *sc, uint8_t submode,
                        const uint8_t *air, unsigned alen) {
  uint32_t hz;
  uint16_t words[8];
  unsigned i;
  if (!api->tx_on || !api->tx_off || !api->rx_hz || !api->settings_read || !api->tune)
    return 0;
  if (api->settings_read(sc->settings, (uint16_t)sizeof sc->settings) != (int)sizeof sc->settings)
    return -17;
  if (sc->settings[KM_SETTINGS_TX_FORBID])
    return -17;
  hz = api->rx_hz();
  if (!fm_ham_hz(hz))
    return -18;
  if (submode == FM_SUBMODE_FSK1200 && api->afsk_tx_send && alen <= 128u) {
    api->tune(hz, 1);
    if (api->tx_on(3000) != 0)
      return -19;
    if (api->afsk_tx_send(air, (uint16_t)(alen * 8u)) != 0) {
      api->tx_off();
      return -20;
    }
    api->tx_off();
  } else if (submode == FM_SUBMODE_PIGFSK && api->fsk_tx_send) {
    for (i = 0; i < 8u; i++) {
      uint8_t hi = (i * 2u < alen) ? air[i * 2u] : 0u;
      uint8_t lo = (i * 2u + 1u < alen) ? air[i * 2u + 1u] : 0u;
      words[i] = (uint16_t)(((uint16_t)hi << 8) | lo);
    }
    api->tune(hz, 1);
    if (api->tx_on(3000) != 0)
      return -19;
    if (api->fsk_tx_send(words) != 0) {
      api->tx_off();
      return -20;
    }
    api->tx_off();
  }
  return 0;
}

/* Encode/validate one multi-mode datagram. Sub-mode 1 = FSK-1200, 2 = MFSK-16, 3 = PIGFSK. */
static int fm_handle_staged(const k6_api_t *api, fm_scratch_t *sc, uint32_t gen) {
  unsigned len = 0, alen = 0;
  uint8_t submode = FM_SUBMODE_FSK1200;
  uint16_t rx_mode = (uint16_t)K6_MODE_FSK_1200;
  const uint8_t *payload = sc->tx_buf;
  unsigned plen;

  if (api->claim_packet((uint16_t)K6_MODE_FSK_1200, gen, sc->tx_buf,
                        (uint16_t)K6MB_MAX_PAYLOAD, &len) != 0)
    return -6;
  if (len == 0 || len > (unsigned)K6MB_MAX_PAYLOAD) {
    api->complete_packet(gen, (int32_t)K6MB_TX_REFUSED);
    return -7;
  }

  plen = len;
  if (len >= 2u && (sc->tx_buf[0] == FM_SUBMODE_FSK1200 ||
                    sc->tx_buf[0] == FM_SUBMODE_MFSK16 ||
                    sc->tx_buf[0] == FM_SUBMODE_PIGFSK)) {
    submode = sc->tx_buf[0];
    payload = sc->tx_buf + 1u;
    plen = len - 1u;
  }
  if (submode == FM_SUBMODE_MFSK16)
    rx_mode = (uint16_t)K6_MODE_MFSK_16;
  else if (submode == FM_SUBMODE_PIGFSK)
    rx_mode = (uint16_t)K6_MODE_PIGFSK;

  /* Verify target & sample service before acknowledging provider handling. */
  if (fm_probe_sample_service(api, sc) != 0) {
    api->complete_packet(gen, (int32_t)K6MB_TX_FAILED);
    return -8;
  }
  alen = fm_encode_air(submode, payload, plen, sc->air_buf, (unsigned)sizeof sc->air_buf);
  if (alen == 0 || fm_try_rf_tx(api, sc, submode, sc->air_buf, alen) != 0) {
    api->complete_packet(gen, (int32_t)K6MB_TX_FAILED);
    return -8;
  }

  /* Publish decoded/looped frame to RX ring so TNC & Native Inbox observe
   * the exact provider sub-mode handling. */
  if (api->publish_rx(rx_mode, payload, (uint16_t)plen) != 0) {
    api->complete_packet(gen, (int32_t)K6MB_TX_FAILED);
    return -9;
  }
  if (api->complete_packet(gen, (int32_t)K6MB_TX_SENT) != 0)
    return -10;
  api->say(submode == FM_SUBMODE_MFSK16 ? "flux-modems: MFSK-16 OK"
                                        : "flux-modems: FSK-1200 OK");
  return 0;
}

int k6_main(const k6_api_t *api) {
  uint32_t room = 0;
  fm_scratch_t *sc;
  uint32_t gen = 0, state = 0;
  int32_t result = 0;
  int rc;

  if (!api || api->level != 27)
    return -3;

  sc = (fm_scratch_t *)api->scratch(&room);
  if (!sc || room < (uint32_t)sizeof *sc)
    return -8;

  if (api->poll_result &&
      api->mb_version == (uint32_t)K6MB_VERSION &&
      api->poll_result(&gen, &state, &result) == 0 &&
      gen != 0 && state == (uint32_t)K6MB_STAGED) {
    if (!api->claim_packet || !api->complete_packet || !api->publish_rx)
      return -3;
    return fm_handle_staged(api, sc, gen);
  }

  /* Interactive / RX-ready self-check when launched directly without staged TX. */
  rc = fm_probe_sample_service(api, sc);
  if (rc != 0)
    return rc;
  api->say("flux-modems: FSK-1200+MFSK-16 ready");
  return 0;
}
