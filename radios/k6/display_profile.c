/* SPDX-License-Identifier: MIT */
#include "display_profile.h"
#include "../../c/k6/k6_mod.h"
const flux_display_caps_t flux_display_k6 = {
    KM_LCD_WIDTH, KM_LCD_HEIGHT, FLUX_PIXEL_MONO1, KM_LCD_CELL_W, KM_LCD_CELL_H
};
