/* UV-21 native U2M API level 3: guarded TX, configurable FSK, and KUL2 PXK6
 * card store services. Kept separate from flux_module_ui2.c so UI2 stays
 * strictly panel/keys only. SPDX-License-Identifier: MIT */
#ifndef FLUX_UV21_MODULE_FSK3_H
#define FLUX_UV21_MODULE_FSK3_H
#include <stdint.h>

void flux_uv21_mod_fsk3_set_hz(uint32_t hz);
void flux_uv21_mod_fsk3_cleanup(uint32_t restore_hz);
int flux_uv21_mod_tx_on(uint32_t max_ms);
void flux_uv21_mod_tx_off(void);
int flux_uv21_mod_fsk_configured(uint32_t op, uint16_t *words, uint32_t n, uint32_t cfg);
int flux_uv21_mod_card_count(void);
int flux_uv21_mod_card_read_slot(unsigned slot, uint8_t *dst, uint32_t cap, uint32_t *out_bytes);
int flux_uv21_mod_card_store(const uint8_t *record, uint32_t bytes);

#endif
