/* UV-21 native U2M API level 3: guarded TX, configurable FSK (BK4829 0x4829),
 * and KUL2 PXK6 card store (IDs 224..233). SPDX-License-Identifier: MIT */
#include "base.h"
#include "hw.h"
#include "wdt.h"
#include "flux_module_fsk3.h"
#include "flux_uv21_storage_layout.h"
#include "../../../c/k6/user_store.h"
#include "../../../c/k6/user_object_ids.h"

#define FSK_CTRL_BASE 0x00F8u
#define PXK6_HDR_BYTES 16u
#define PXK6_CRC_LEN 4u
#define PXK6_MAX_BYTES 2800u

#ifndef FLUX_UV21_CONFIG_FSK
#if !defined(FLUX_WITH_SURF) || !defined(FLUX_WITH_EXPLORE) || !FLUX_WITH_SURF || !FLUX_WITH_EXPLORE
#define FLUX_UV21_CONFIG_FSK 1
#else
#define FLUX_UV21_CONFIG_FSK 0
#endif
#endif

#if FLUX_UV21_CONFIG_FSK
int nor_erase_4k(uint32_t addr);
int nor_prog_page(uint32_t addr, const uint8_t *buf, uint32_t n);

extern uint8_t _ebss[];
static uint32_t mod_hz;

/* Allow buffers in the 12 KiB module arena OR in the calling module's stack
 * frame above our own SP (up to _estack = 0x20004000), while rejecting resident
 * firmware .data/.bss, our own stack frame, Flash, and MMIO. */
static int in_module_ram(const void *p, uint32_t bytes) {
  uintptr_t addr = (uintptr_t)p;
  uintptr_t abase = (uintptr_t)arena;
  uintptr_t cur_sp;
  uintptr_t stk_top = 0x20004000u;
  uintptr_t ebss = (uintptr_t)_ebss;
  if (!p) return 0;
  if (addr >= abase && addr <= abase + ARENA_BYTES && bytes <= (abase + ARENA_BYTES) - addr)
    return 1;
  __asm volatile("mov %0, sp" : "=r"(cur_sp));
  if (cur_sp < ebss) cur_sp = ebss;
  if (addr >= cur_sp && addr <= stk_top && bytes <= stk_top - addr)
    return 1;
  return 0;
}

static uint16_t be16_u(const uint8_t *p) {
  return (uint16_t)(((uint16_t)p[0] << 8) | p[1]);
}

static uint32_t be32_u(const uint8_t *p) {
  return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) |
         ((uint32_t)p[2] << 8) | (uint32_t)p[3];
}

static uint32_t crc32_ieee(const uint8_t *data, uint32_t n) {
  uint32_t crc = 0xFFFFFFFFu;
  while (n--) {
    crc ^= *data++;
    for (unsigned i = 0; i < 8u; ++i)
      crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1u)));
  }
  return ~crc;
}

static void fsk_hw_exit(void) {
  bk_write_reg(0x59u, FSK_CTRL_BASE);
  bk_write_reg(0x3Fu, 0x0000u);
  bk_write_reg(0x02u, 0x0000u);
  bk_write_reg(0x70u, 0x0000u);
  bk_write_reg(0x58u, 0x0000u);
}

void flux_uv21_mod_fsk3_set_hz(uint32_t hz) {
  mod_hz = hz;
}

void flux_uv21_mod_fsk3_cleanup(uint32_t restore_hz) {
  fsk_hw_exit();
  if (flux_uv21_txdog_armed())
    flux_uv21_tx_end(restore_hz);
  else if (restore_hz)
    bk_tune(restore_hz, 1);
  mod_hz = restore_hz;
}

int flux_uv21_mod_tx_on(uint32_t max_ms) {
  surf_check_power_off();
  if (!mod_hz) return -1;
  fsk_hw_exit();
  return flux_uv21_tx_begin_bounded(mod_hz, max_ms);
}

void flux_uv21_mod_tx_off(void) {
  fsk_hw_exit();
  flux_uv21_tx_end(mod_hz);
}

/* op=0 RX start, 1 RX read (0 not ready, n words received), 2 TX (0 ok), 3 FSK stop. */
int flux_uv21_mod_fsk_configured(uint32_t op, uint16_t *words, uint32_t n, uint32_t cfg) {
  surf_check_power_off();
  if (op == 3u) {
    fsk_hw_exit();
    return 0;
  }
  if (n == 0u || n > 128u || (cfg >> 24) != 0u || op > 2u)
    return -1;
  if (op != 0u && (((uintptr_t)words & 1u) != 0u || !in_module_ram(words, n * 2u)))
    return -1;
  uint32_t baud = cfg & 0xFFFFu;
  uint32_t gain = (cfg >> 16) & 0xFFu;
  if ((baud != 1200u && baud != 2400u) || gain < 16u || gain > 96u)
    return -1;
  int tx_active = flux_uv21_txdog_armed();
  if (tx_active != (op == 2u ? 1 : 0))
    return -1;

  if (op == 1u) {
    if ((bk_read_reg(0x5Du) >> 8) != (n * 2u - 1u))
      return -1;
    if ((bk_read_reg(0x3Fu) & 0x2000u) == 0u || (bk_read_reg(0x0Cu) & 1u) == 0u)
      return 0;
    for (uint32_t i = 0; i < n; ++i)
      words[i] = bk_read_reg(0x5Fu);
    bk_write_reg(0x02u, 0x0000u);
    return (int)n;
  }

  bk_write_reg(0x59u, FSK_CTRL_BASE);
  bk_write_reg(0x02u, 0x0000u);
  bk_write_reg(0x3Fu, op == 2u ? 0x8000u : 0x2000u);
  bk_write_reg(0x58u, (baud == 2400u && op == 0u) ? 0x00E9u : 0x00E1u);
  bk_write_reg(0x70u, (uint16_t)(0x0080u | gain));
  bk_write_reg(0x72u, baud == 2400u ? 0x60CAu : 0x3065u);
  bk_write_reg(0x5Au, 0x076Bu);
  bk_write_reg(0x5Bu, 0x3E36u);
  bk_write_reg(0x5Cu, 0x5625u);
  bk_write_reg(0x5Du, (uint16_t)((n * 2u - 1u) << 8));

  if (op == 0u) {
    bk_write_reg(0x59u, FSK_CTRL_BASE | 0x4000u);
    bk_write_reg(0x59u, FSK_CTRL_BASE | 0x1000u);
    return 0;
  }

  bk_write_reg(0x59u, FSK_CTRL_BASE | 0x8000u);
  bk_write_reg(0x59u, FSK_CTRL_BASE);
  for (uint32_t i = 0; i < n; ++i)
    bk_write_reg(0x5Fu, words[i]);
  bk_write_reg(0x59u, FSK_CTRL_BASE | 0x0800u);

  uint32_t polls = baud == 1200u ? 400u : 220u;
  int ok = 0;
  for (uint32_t p = 0; p < polls; ++p) {
    delay_ms(5);
    surf_check_power_off();
    if (!flux_uv21_txdog_armed())
      break;
    if ((bk_read_reg(0x0Cu) & 1u) != 0u) {
      ok = 1;
      break;
    }
  }
  fsk_hw_exit();
  surf_check_power_off();
  if (!ok) {
    flux_uv21_mod_tx_off();
    return -2;
  }
  return 0;
}

static int card_nor_read(uint32_t a, void *p, uint32_t n) {
  if (!flux_uv21_store_contains(a, n)) return -1;
  for (uint32_t i = 0; i < n;) {
    uint32_t k = n - i;
    if (k > 256u) k = 256u;
    surf_check_power_off();
    nor_read(a + i, (uint8_t *)p + i, k);
    i += k;
  }
  return 0;
}

static int card_nor_deny_prog(uint32_t a, const void *p, uint32_t n) {
  (void)a; (void)p; (void)n; return -1;
}
static int card_nor_deny_erase(uint32_t a) { (void)a; return -1; }

static int card_nor_prog(uint32_t a, const void *p, uint32_t n) {
  if (!flux_uv21_store_contains(a, n)) return -1;
  const uint8_t *src = (const uint8_t *)p;
  for (uint32_t off = 0; off < n;) {
    uint32_t page_rem = 256u - ((a + off) & 0xFFu);
    uint32_t chunk = n - off;
    if (chunk > page_rem) chunk = page_rem;
    surf_check_power_off();
    if (nor_prog_page(a + off, src + off, chunk)) return -1;
    off += chunk;
  }
  return 0;
}

static int card_nor_erase(uint32_t a) {
  if (!flux_uv21_store_contains(a, KL_SECTOR) || (a & (KL_SECTOR - 1u))) return -1;
  surf_check_power_off();
  return nor_erase_4k(a);
}

static const kl_flash_t g_card_ro = {card_nor_read, card_nor_deny_prog, card_nor_deny_erase};
static const kl_flash_t g_card_rw = {card_nor_read, card_nor_prog, card_nor_erase};

static int is_pxk6_hdr(const uint8_t h[PXK6_HDR_BYTES], uint32_t total_len) {
  return total_len >= PXK6_HDR_BYTES + PXK6_CRC_LEN &&
         total_len <= PXK6_MAX_BYTES &&
         h[0] == 'P' && h[1] == 'X' && h[2] == 'K' && h[3] == '6' &&
         h[4] == 1u &&
         (uint32_t)PXK6_HDR_BYTES + be16_u(h + 14) + PXK6_CRC_LEN == total_len;
}

__attribute__((noinline)) int flux_uv21_mod_card_count(void) {
  if (flux_uv21_txdog_armed()) return -1;
  ku_dir_t d;
  if (ku_open(&d, &g_card_ro)) return 0;
  int count = 0;
  uint8_t h[PXK6_HDR_BYTES];
  for (unsigned i = 0; i < KU_OBJECT_CARD_STORE_COUNT; ++i) {
    uint32_t addr;
    unsigned len;
    if (ku_lookup(&d, KU_OBJECT_CARD_STORE_BASE + i, &addr, &len)) continue;
    if (len >= PXK6_HDR_BYTES && !card_nor_read(addr, h, PXK6_HDR_BYTES) && is_pxk6_hdr(h, len))
      ++count;
  }
  return count;
}

__attribute__((noinline)) int flux_uv21_mod_card_read_slot(unsigned slot, uint8_t *dst,
                                                           uint32_t cap, uint32_t *out_bytes) {
  if (flux_uv21_txdog_armed() || !out_bytes || !cap || !in_module_ram(dst, cap) ||
      !in_module_ram(out_bytes, sizeof(*out_bytes)))
    return -1;
  ku_dir_t d;
  if (ku_open(&d, &g_card_ro)) return -1;
  unsigned seen = 0;
  uint8_t h[PXK6_HDR_BYTES];
  for (unsigned i = 0; i < KU_OBJECT_CARD_STORE_COUNT; ++i) {
    uint32_t addr;
    unsigned len;
    if (ku_lookup(&d, KU_OBJECT_CARD_STORE_BASE + i, &addr, &len)) continue;
    if (len < PXK6_HDR_BYTES || card_nor_read(addr, h, PXK6_HDR_BYTES) || !is_pxk6_hdr(h, len))
      continue;
    if (seen++ != slot) continue;
    if (len > cap || card_nor_read(addr, dst, len)) return -1;
    if (crc32_ieee(dst, len - PXK6_CRC_LEN) != be32_u(dst + len - PXK6_CRC_LEN))
      return -1;
    *out_bytes = len;
    return 0;
  }
  return -1;
}

__attribute__((noinline)) int flux_uv21_mod_card_store(const uint8_t *record, uint32_t bytes) {
  if (flux_uv21_txdog_armed() || !in_module_ram(record, bytes)) return -1;
  if (!is_pxk6_hdr(record, bytes)) return -1;
  if (crc32_ieee(record, bytes - PXK6_CRC_LEN) != be32_u(record + bytes - PXK6_CRC_LEN))
    return -1;
  ku_dir_t d;
  if (ku_open(&d, &g_card_rw)) return -1;
  uint16_t want_id = be16_u(record + 6);
  int free_slot = -1;
  int match_slot = -1;
  uint8_t h[PXK6_HDR_BYTES];
  for (unsigned i = 0; i < KU_OBJECT_CARD_STORE_COUNT; ++i) {
    uint32_t addr;
    unsigned len;
    if (ku_lookup(&d, KU_OBJECT_CARD_STORE_BASE + i, &addr, &len)) {
      if (free_slot < 0) free_slot = (int)i;
      continue;
    }
    if (len >= PXK6_HDR_BYTES && !card_nor_read(addr, h, PXK6_HDR_BYTES) && is_pxk6_hdr(h, len)) {
      if (be16_u(h + 6) == want_id) {
        match_slot = (int)i;
        break;
      }
    }
  }
  int chosen = match_slot >= 0 ? match_slot : free_slot;
  if (chosen < 0) return -1;
  if (ku_put(&d, &g_card_rw, KU_OBJECT_CARD_STORE_BASE + (unsigned)chosen, record, bytes))
    return -1;
  return chosen;
}
#else
void flux_uv21_mod_fsk3_set_hz(uint32_t hz) { (void)hz; }
void flux_uv21_mod_fsk3_cleanup(uint32_t restore_hz) { (void)restore_hz; }
int flux_uv21_mod_tx_on(uint32_t max_ms) { (void)max_ms; return -1; }
void flux_uv21_mod_tx_off(void) {}
int flux_uv21_mod_fsk_configured(uint32_t op, uint16_t *words, uint32_t n, uint32_t cfg) {
  (void)op; (void)words; (void)n; (void)cfg; return -1;
}
int flux_uv21_mod_card_count(void) { return -1; }
int flux_uv21_mod_card_read_slot(unsigned slot, uint8_t *dst, uint32_t cap, uint32_t *out_bytes) {
  (void)slot; (void)dst; (void)cap; (void)out_bytes; return -1;
}
int flux_uv21_mod_card_store(const uint8_t *record, uint32_t bytes) {
  (void)record; (void)bytes; return -1;
}
#endif
