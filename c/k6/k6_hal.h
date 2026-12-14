/* Flux Board & RF Hardware Abstraction Layer (HAL) interface.
 * Isolates target-specific RFIC, display, PTT/watchdog, and SPI storage
 * from the shared Flux Core OS across k6-fd6818b, k6-fd6818, and uv21.
 * SPDX-License-Identifier: MIT */
#ifndef K6_HAL_H
#define K6_HAL_H

#include <stdint.h>
#include "k6_display.h"

#define K6_HAL_ABI_VERSION 1u

#define K6_HAL_CAP_FSK_RAW   (1u << 0)
#define K6_HAL_CAP_AFSK      (1u << 1)
#define K6_HAL_CAP_TXDOG     (1u << 2)
#define K6_HAL_CAP_SPILIB    (1u << 3)
#define K6_HAL_CAP_COLOR_TFT (1u << 4)

typedef struct {
  uint32_t abi_version;
  uint32_t chip_id;
  uint32_t caps;
  const char *target_id;
  void *ctx;
  k6_disp_info_t (*disp_info)(void *ctx);
  int (*disp_flush)(void *ctx);
  int (*rf_tune)(void *ctx, uint32_t hz, int wide);
  int (*rf_rssi_dbm)(void *ctx);
  int (*rf_tx_on)(void *ctx, uint32_t max_ms);
  void (*rf_tx_off)(void *ctx);
  int (*flash_read)(void *ctx, uint32_t addr, uint8_t *out, uint32_t len);
} k6_hal_t;

static inline int k6_hal_validate(const k6_hal_t *hal) {
  k6_disp_info_t d;
  if (!hal || hal->abi_version != K6_HAL_ABI_VERSION || !hal->target_id) return -1;
  if (!hal->disp_info || !hal->disp_flush || !hal->rf_tune ||
      !hal->rf_rssi_dbm || !hal->rf_tx_off || !hal->flash_read)
    return -2;
  d = hal->disp_info(hal->ctx);
  if (d.width == 0u || d.height == 0u || (d.bpp != 1u && d.bpp != 16u)) return -3;
  if ((hal->caps & K6_HAL_CAP_COLOR_TFT) && !(d.flags & K6_DISP_FLAG_COLOR)) return -4;
  return 0;
}

#endif
