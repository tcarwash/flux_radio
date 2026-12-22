/* UV-21 native U2M API level 2/3: append-only module view, RGB565 row blit,
 * and key polling/identity. API level 1/2 offset order/prefix and module ABI
 * number stay unchanged. Do not expose GPIO, RF PA or flash here.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_UV21_MODULE_UI2_H
#define FLUX_UV21_MODULE_UI2_H
#include <stdint.h>
void flux_uv21_mod_ui_reset(void);
void flux_uv21_mod_ui_text(unsigned line,const char *value);
void flux_uv21_mod_ui_bar(unsigned line,uint32_t numerator,uint32_t denominator);
int flux_uv21_mod_ui_flush(void);
int flux_uv21_mod_key_poll(void);
int flux_uv21_mod_key_identity(void);
int flux_uv21_mod_ui_rgb565_row(unsigned x,unsigned y,const uint16_t *px,unsigned w);
#endif
