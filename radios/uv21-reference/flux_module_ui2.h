/* UV-21 native U2M API level 2: append-only module view and key polling.
 * API level 1 offset order/prefix, module ABI number, signing and RX-only
 * gates are unchanged. Do not expose GPIO, RF PA or flash.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_UV21_MODULE_UI2_H
#define FLUX_UV21_MODULE_UI2_H
#include <stdint.h>
void flux_uv21_mod_ui_reset(void);
void flux_uv21_mod_ui_text(unsigned line,const char *value);
void flux_uv21_mod_ui_bar(unsigned line,uint32_t numerator,uint32_t denominator);
int flux_uv21_mod_ui_flush(void);
int flux_uv21_mod_key_poll(void);
#endif
