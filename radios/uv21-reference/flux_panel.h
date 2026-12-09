/* Immediate RGB565 drawing, no framebuffer. SPDX-License-Identifier: MIT */
#ifndef FLUX_UV21_PANEL_H
#define FLUX_UV21_PANEL_H
#include "../../../c/common/flux_display.h"
extern const flux_display_caps_t flux_uv21_display;
extern const flux_display_ops_t flux_uv21_panel;
void flux_uv21_status(uint32_t hz);
uint32_t flux_uv21_home(uint32_t hz);
#endif
