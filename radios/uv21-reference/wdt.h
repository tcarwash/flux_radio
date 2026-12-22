/* UV-21 hardware independent watchdog (AT32F421 WDT) and TX timeout cutoff.
 * SPDX-License-Identifier: MIT */
#ifndef UV21_WDT_H
#define UV21_WDT_H
#include <stdint.h>

void flux_uv21_wdt_init(void);
void flux_uv21_wdt_kick(void);
void flux_uv21_txdog_arm(uint32_t max_ms);
void flux_uv21_txdog_disarm(void);
void flux_uv21_txdog_poll(void);
int flux_uv21_txdog_armed(void);
int flux_uv21_tx_begin_bounded(uint32_t hz, uint32_t max_ms);
int flux_uv21_tx_begin(uint32_t hz);
void flux_uv21_tx_end(uint32_t hz);
int flux_uv21_ptt_held(void);

#endif
