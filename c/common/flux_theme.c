/* Small built-in palettes for embedded RGB565 displays; no dynamic memory.
 * Include status colors in each theme so TX/warning remain distinguishable,
 * with literal text labels always required by the UI.
 * SPDX-License-Identifier: MIT */
#include "flux_theme.h"

typedef struct {
    const char *name;
    uint16_t roles[FLUX_UI_ROLE_COUNT];
    uint16_t waterfall[16];
} flux_palette_t;

static const flux_palette_t palettes[FLUX_THEME_COUNT] = {
    /* Existing Flux colors and spectrum palette are byte-for-byte preserved. */
    {"FLUX DARK",
     {0x08c4,0xf7bf,0x9d35,0x4e7b,0x24af,0xffff,0x5ee8,0xfa49,0xfde0},
     {0x08c4,0x10e7,0x192c,0x1951,0x2175,0x2297,0x2397,0x2c76,
      0x35b4,0x46b0,0x67a8,0x9fa5,0xcfa4,0xfec4,0xfdc6,0xffff}},
    {"AMBER",
     {0x1000,0xffb0,0xad68,0xfd00,0x8200,0xffff,0xff80,0x07ff,0xffe0},
     {0x1000,0x1800,0x2800,0x4000,0x5800,0x7800,0x9800,0xb000,
      0xc880,0xe100,0xfb00,0xfc60,0xfde0,0xfed0,0xffb0,0xffff}},
    {"ARCTIC",
     {0x0029,0xefff,0x9517,0x77ff,0x1cb8,0xffff,0x07ff,0xfd96,0xffc0},
     {0x0029,0x004d,0x0870,0x10d4,0x1137,0x11bb,0x125f,0x12ff,
      0x2bff,0x64ff,0x8d7f,0xb5ff,0xd6ff,0xefff,0xf7ff,0xffff}},
    {"CONTRAST",
     {0x0000,0xffff,0xbdf7,0xffff,0xffff,0x0000,0x07e0,0xf800,0xffe0},
     {0x0000,0x0000,0x0000,0x0841,0x18c3,0x2945,0x39c7,0x528a,
      0x6b4d,0x8410,0xa514,0xbdf7,0xce79,0xe71c,0xffff,0xffff}},
};

static uint8_t active; /* BSS default is FLUX DARK */
static uint8_t custom_on;
static uint32_t generation;
static uint16_t custom_roles[FLUX_UI_ROLE_COUNT];
static uint16_t custom_waterfall[16];

unsigned flux_theme_current(void) { return custom_on ? FLUX_THEME_COUNT : active; }
unsigned flux_theme_custom_active(void) { return custom_on; }
uint32_t flux_theme_generation(void) { return generation; }

int flux_theme_select(unsigned id) {
    if (id >= FLUX_THEME_COUNT) return 0;
    if (active != id || custom_on) ++generation;
    active = (uint8_t)id;
    custom_on = 0;
    return 1;
}

const char *flux_theme_name(unsigned id) {
    if (id == FLUX_THEME_COUNT && custom_on) return "DESIGNER";
    return id < FLUX_THEME_COUNT ? palettes[id].name : 0;
}

/* RGB565 channel interpolation needs no framebuffer or floating point.
 * Called once per palette upload (16 entries), never for every LCD pixel. */
static uint16_t mix565(uint16_t a,uint16_t b,unsigned step) {
    const unsigned ar=(a>>11)&31u,ag=(a>>5)&63u,ab=a&31u;
    const unsigned br=(b>>11)&31u,bg=(b>>5)&63u,bb=b&31u;
    const unsigned r=(ar*(15u-step)+br*step+7u)/15u;
    const unsigned g=(ag*(15u-step)+bg*step+7u)/15u;
    const unsigned bl=(ab*(15u-step)+bb*step+7u)/15u;
    return (uint16_t)((r<<11)|(g<<5)|bl);
}

int flux_theme_custom_set(const uint16_t c[FLUX_THEME_DESIGN_ROLE_COUNT]) {
    if (!c || c[FLUX_THEME_DESIGN_BG] == c[FLUX_THEME_DESIGN_TEXT] ||
        c[FLUX_THEME_DESIGN_BG] == c[FLUX_THEME_DESIGN_ACCENT] ||
        c[FLUX_THEME_DESIGN_BG] == c[FLUX_THEME_DESIGN_WATERFALL] ||
        c[FLUX_THEME_DESIGN_BG] == c[FLUX_THEME_DESIGN_WARNING])
        return 0;
    const uint16_t temp[FLUX_UI_ROLE_COUNT] = {
        c[FLUX_THEME_DESIGN_BG], c[FLUX_THEME_DESIGN_TEXT],
        c[FLUX_THEME_DESIGN_MUTED], c[FLUX_THEME_DESIGN_ACCENT],
        c[FLUX_THEME_DESIGN_ACCENT], c[FLUX_THEME_DESIGN_BG],
        c[FLUX_THEME_DESIGN_SIGNAL], c[FLUX_THEME_DESIGN_WARNING],
        c[FLUX_THEME_DESIGN_WARNING]
    };
    for (unsigned i=0;i<FLUX_UI_ROLE_COUNT;i++) custom_roles[i]=temp[i];
    for (unsigned i=0;i<16;i++)
        custom_waterfall[i]=mix565(c[FLUX_THEME_DESIGN_BG],
                                  c[FLUX_THEME_DESIGN_WATERFALL],i);
    custom_on=1;
    ++generation;
    return 1;
}

void flux_theme_custom_reset(void) {
    if (custom_on) ++generation;
    custom_on=0;
}

uint16_t flux_theme_color(flux_color_role_t role) {
    if ((unsigned)role >= FLUX_UI_ROLE_COUNT) return 0;
    return custom_on ? custom_roles[role] : palettes[active].roles[role];
}

uint16_t flux_theme_waterfall(uint8_t intensity) {
    return custom_on ? custom_waterfall[intensity >> 4] :
                       palettes[active].waterfall[intensity >> 4];
}
