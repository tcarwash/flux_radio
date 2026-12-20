/* Host test for the K6 -> v1 shim (c/common/flux_v1_k6_shim.c). SPDX-License-Identifier: MIT */
#include <string.h>
#include <stdio.h>
#include "flux_mod_v1.h"
#include "../../c/k6/k6_mod.h"

int flux_v1_from_k6(const k6_api_t *k, flux_v1_t *out);
typedef struct {
  int slot;
  int (*lookup)(unsigned id, uint32_t *addr, uint32_t *len);
  int (*read)(uint32_t addr, void *buf, uint32_t n);
  int (*write)(unsigned id, uint32_t off, const void *buf, uint32_t n);
} flux_v1_k6_store_t;
void flux_v1_k6_set_store(const flux_v1_k6_store_t *store);

static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); fails++; } } while (0)

static int g_poll = 0;
static int fake_key_poll(void) { return g_poll; }
static int g_id = -1;
static int fake_key_identity(void) { return g_id; }
static uint32_t fake_ms(void) { return 1234u; }
static uint16_t fake_fd_read(uint8_t reg) { (void)reg; return 0u; }
static uint8_t g_store_mem[1024];
static uint32_t g_store_len = 0;
static int fake_store_lookup(unsigned id, uint32_t *addr, uint32_t *len) {
  if (id != 192u || g_store_len == 0u) return -1;
  *addr = 0u; *len = g_store_len; return 0;
}
static int fake_store_read(uint32_t addr, void *buf, uint32_t n) {
  if (addr + n > sizeof g_store_mem) return -1;
  memcpy(buf, g_store_mem + addr, n); return 0;
}
static int fake_store_write(unsigned id, uint32_t off, const void *buf, uint32_t n) {
  if (id != 192u || off + n > sizeof g_store_mem) return -1;
  memcpy(g_store_mem + off, buf, n);
  if (off + n > g_store_len) g_store_len = off + n;
  return (int)n;
}

int main(void) {
  k6_api_t k;
  flux_v1_t v;
  memset(&k, 0, sizeof k);
  memset(&v, 0, sizeof v);
  k.abi = KM_ABI;
  k.level = 27;
  k.key_poll = fake_key_poll;
  k.ms = fake_ms;
  k.fd_read = fake_fd_read;

  CHECK(flux_v1_from_k6(&k, &v) == FLUX_OK);
  CHECK(v.abi == FLUX_ABI);
  CHECK(flux_has(&v, FLUX_CAP_TX));
  CHECK(flux_has(&v, FLUX_CAP_PACKET_MAILBOX));
  CHECK(flux_has(&v, FLUX_CAP_KEY_EVENTS));
  CHECK(!flux_has(&v, FLUX_CAP_STORE));        /* no v1 store on K6 yet */
  CHECK(!flux_has(&v, FLUX_CAP_SETTINGS_WRITE));
  CHECK(v.ms() == 1234u);

  /* virtual key N = 2 + N: key_held(N) is 1, every other key is 0 */
  g_poll = 2 + FLUX_KEY_MENU;
  CHECK(v.key_held(FLUX_KEY_MENU) == 1);
  CHECK(v.key_held(FLUX_KEY_UP) == 0);
  /* physical press reports 1 with no identity: no key is reported held */
  g_poll = 1;
  CHECK(v.key_held(FLUX_KEY_MENU) == 0);
  /* UV-21 SELECT and SIDE3 have no K6 id */
  CHECK(v.key_held(FLUX_KEY_SELECT) == FLUX_E_UNSUPPORTED);
  /* level 33: key_identity reports physical keys */
  k.level = 33; k.key_identity = fake_key_identity;
  g_poll = 1; g_id = FLUX_KEY_MENU;
  CHECK(v.key_held(FLUX_KEY_MENU) == 1);
  CHECK(v.key_held(FLUX_KEY_UP) == 0);
  g_id = -1;
  CHECK(v.key_held(FLUX_KEY_MENU) == 0);
  k.level = 27; k.key_identity = 0;

  /* stubs and gated calls answer explicitly */
  CHECK(v.store_read(0, 0, 0) == FLUX_E_UNSUPPORTED);
  {
    flux_v1_k6_store_t st = { 0, fake_store_lookup, fake_store_read, fake_store_write };
    uint8_t out[8] = {0};
    k.level = 34;
    flux_v1_k6_set_store(&st);
    CHECK(flux_v1_from_k6(&k, &v) == FLUX_OK);
    CHECK(flux_has(&v, FLUX_CAP_STORE));
    CHECK(v.store_write(0, "abc", 3) == 3);
    CHECK(v.store_read(0, out, 3) == 3);
    CHECK(memcmp(out, "abc", 3) == 0);
    CHECK(v.store_read(1024, out, 1) == FLUX_E_RANGE);
    CHECK(v.store_write(1022, "xyz", 4) == FLUX_E_RANGE);
    flux_v1_k6_set_store(0);
    k.level = 27;
  }
  CHECK(v.inbox_post(0, "x", "y") == FLUX_E_UNSUPPORTED);
  CHECK(v.key_event(0) == FLUX_E_UNSUPPORTED);

  /* a level-2 table: receive only, no TX, no mailbox, no screen */
  memset(&k, 0, sizeof k);
  k.abi = KM_ABI; k.level = 2; k.key_poll = fake_key_poll; k.ms = fake_ms; k.fd_read = fake_fd_read;
  memset(&v, 0, sizeof v);
  CHECK(flux_v1_from_k6(&k, &v) == FLUX_OK);
  CHECK(!flux_has(&v, FLUX_CAP_TX));
  CHECK(!flux_has(&v, FLUX_CAP_PACKET_MAILBOX));
  CHECK(!flux_has(&v, FLUX_CAP_THEMED_SCREEN));
  CHECK(v.screen_text(0, FLUX_ROLE_FG, "x") == FLUX_E_UNSUPPORTED);
  CHECK(v.stage_packet(1, 0, 0) == FLUX_E_UNSUPPORTED);
  CHECK(v.tx_on(10) == FLUX_E_UNSUPPORTED);
  CHECK(!flux_has(&v, FLUX_CAP_FSK_RX));
  CHECK(!flux_has(&v, FLUX_CAP_FSK_TX));
  CHECK(!flux_has(&v, FLUX_CAP_CARD_STORE));
  CHECK(!flux_has(&v, FLUX_CAP_RGB565_ROW));
  CHECK(v.fsk_rx_start(1200u, 78u) == FLUX_E_UNSUPPORTED);
  CHECK(v.fsk_rx_ready() == 0);
  CHECK(v.fsk_tx_frame(0, 0, 0u) == FLUX_E_UNSUPPORTED);
  CHECK(v.card_store_record(0, 0u) == FLUX_E_UNSUPPORTED);
  CHECK(v.rgb565_row(0, 0, 0, 128u) == FLUX_E_UNSUPPORTED);

  if (fails == 0) printf("flux_v1 shim: all checks passed\n");
  return fails ? 1 : 0;
}
