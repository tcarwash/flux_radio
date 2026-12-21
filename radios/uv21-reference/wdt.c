/* UV-21 hardware independent watchdog (AT32F421 WDT @ 0x40003000) and
 * bounded TX deadline cutoff (txdog). SPDX-License-Identifier: MIT */
#include "wdt.h"
#include "base.h"
#include "hw.h"

#define WDT_CMD REG(0x40003000u)
#define WDT_DIV REG(0x40003004u)
#define WDT_RLD REG(0x40003008u)
#define WDT_STS REG(0x4000300Cu)

#define WDT_KEY_UNLOCK 0x5555u
#define WDT_KEY_RELOAD 0xAAAAu
#define WDT_KEY_START  0xCCCCu
#define WDT_DIV_256    6u     /* 40 kHz / 256 ~= 156 Hz (6.4 ms/tick) */
#define WDT_RLD_10S    1562u  /* ~10.0 s hardware watchdog backstop */
#define TXDOG_MAX_MS   15000u

static uint8_t txdog_active;
static uint8_t ptt_latched;
static uint32_t txdog_deadline;

void flux_uv21_wdt_init(void) {
  WDT_CMD = WDT_KEY_START;
  WDT_CMD = WDT_KEY_UNLOCK;
  WDT_DIV = WDT_DIV_256;
  WDT_RLD = WDT_RLD_10S;
  WDT_CMD = WDT_KEY_RELOAD;
  txdog_active = 0;
  ptt_latched = 0;
  txdog_deadline = 0;
}

void flux_uv21_txdog_arm(uint32_t max_ms) {
  if (max_ms == 0u || max_ms > TXDOG_MAX_MS) max_ms = TXDOG_MAX_MS;
  txdog_deadline = uptime_ticks() + max_ms * 10u;
  txdog_active = 1u;
}

static __attribute__((noinline)) void tx_hardware_off(void) {
  bk_write_reg(0x36u, 0x0022u); /* PA_OFF */
  bk_write_reg(0x30u, 0xBFF1u); /* RX state */
  bk_gpio_out(2u, 0u);          /* UHF TX PA off */
  bk_gpio_out(3u, 0u);          /* VHF TX PA off */
  bk_gpio_out(5u, 0u);          /* TX LED off */
}

void flux_uv21_txdog_disarm(void) {
  tx_hardware_off();
  txdog_active = 0;
}

__attribute__((noinline)) void flux_uv21_txdog_poll(void) {
  if (txdog_active && (int32_t)(uptime_ticks() - txdog_deadline) >= 0) {
    tx_hardware_off();
    txdog_active = 0;
    ptt_latched = 1u; /* require PTT release before re-keying */
    con_puts("txdog cutoff");
    con_nl();
  }
}

void flux_uv21_wdt_kick(void) {
  WDT_CMD = WDT_KEY_RELOAD;
  flux_uv21_txdog_poll();
}

int flux_uv21_txdog_armed(void) {
  return (int)txdog_active;
}

#ifndef UV21_TX_BAND_LOCK
#define UV21_TX_BAND_LOCK 1 /* default FCC (144-148 / 420-450 MHz) */
#endif

static int tx_band_allowed(uint32_t hz) {
  switch (UV21_TX_BAND_LOCK) {
    case 0: /* CE */
      return (hz >= 144000000u && hz <= 146000000u) || (hz >= 430000000u && hz <= 440000000u);
    case 1: /* FCC */
    case 7: /* CA */
      return (hz >= 144000000u && hz <= 148000000u) || (hz >= 420000000u && hz <= 450000000u);
    case 2: /* GB */
      return (hz >= 144000000u && hz <= 146000000u) || (hz >= 430000000u && hz <= 440000000u);
    case 3: /* 400-430 */
      return (hz >= 144000000u && hz <= 146000000u) || (hz >= 400000000u && hz <= 430000000u);
    case 4: /* 400-438 */
      return (hz >= 144000000u && hz <= 146000000u) || (hz >= 400000000u && hz <= 438000000u);
    case 5: /* PMR446 */
      return (hz >= 446000000u && hz <= 446200000u);
    case 6: /* GMRS/FRS + MURS */
      return (hz >= 151820000u && hz <= 154600000u) || (hz >= 462550000u && hz <= 467725000u);
    case 8: /* All locked */
      return 0;
    case 9: /* Unrestricted (hardware limits only) */
      return (hz >= 136000000u && hz <= 174000000u) || (hz >= 400000000u && hz <= 470000000u);
    default:
      return 0;
  }
}

/* Sample active-low PTT on PA10 (shared with UART_RX): require >= 40 ms
 * continuous low so 115200-baud UART start/data bits never key TX. */
static uint32_t ptt_low_since;
static uint8_t ptt_was_low;

int flux_uv21_ptt_held(void) {
  if (gpio_get(UART_RX) != 0u) {
    ptt_was_low = 0;
    ptt_latched = 0;
    return 0;
  }
  if (ptt_latched) return 0;
  uint32_t now = uptime_ticks();
  if (!ptt_was_low) {
    ptt_was_low = 1u;
    ptt_low_since = now;
    return 0;
  }
  return (now - ptt_low_since) >= 400u; /* 400 * 100 us = 40 ms */
}

__attribute__((noinline)) int flux_uv21_tx_begin_bounded(uint32_t hz, uint32_t max_ms) {
  if (!max_ms || !tx_band_allowed(hz)) return -1;
  if (txdog_active) return -2;
  bk_tune(hz, 1);
  if (rx_path_get_mode() != 0u) {
    gpio_set(RX_UHF, 0u);
    gpio_set(RX_VHF, 0u);
  }
  flux_uv21_txdog_arm(max_ms);
  int uhf = hz >= 300000000u;
  bk_gpio_out(uhf ? 2u : 3u, 1u); /* GPIO2 UHF PA, GPIO3 VHF PA */
  bk_gpio_out(5u, 1u);            /* TX LED */
  bk_write_reg(0x30u, 0x0000u);   /* clean BK4829 state transition */
  bk_write_reg(0x30u, 0xC1FEu);   /* BK4829 TX enable */
  bk_write_reg(0x36u, uhf ? 0x6FA2u : 0x6F88u); /* PACTL on (bit 7) + band gain */
  con_puts("flux tx on");
  con_kv_hex("hz", hz, 8);
  con_nl();
  return 0;
}

__attribute__((noinline)) int flux_uv21_tx_begin(uint32_t hz) {
  if (!tx_band_allowed(hz)) return 0;
  if (txdog_active) return 1;
  return flux_uv21_tx_begin_bounded(hz, TXDOG_MAX_MS) == 0 ? 1 : 0;
}

__attribute__((noinline)) void flux_uv21_tx_end(uint32_t hz) {
  if (!txdog_active) return;
  flux_uv21_txdog_disarm();
  bk_tune(hz, 1);
  con_puts("flux tx off");
  con_nl();
}
