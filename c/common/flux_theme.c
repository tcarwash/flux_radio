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

static int palette_valid(const uint16_t *c){
    return c&&c[0]!=c[1]&&c[0]!=c[2]&&c[0]!=c[5]&&c[0]!=c[6];
}
static int asset_crc(const uint8_t *b,unsigned n){
    uint16_t crc=0;
    for(unsigned i=0;i<n-2;i++){
        crc^=(uint16_t)b[i]<<8;
        for(unsigned j=0;j<8;j++)crc=(uint16_t)((crc<<1)^((crc&0x8000u)?0x1021u:0u));
    }
    return crc==((uint16_t)b[n-2]<<8|b[n-1]);
}
static int decode_colors(uint16_t *c,const uint8_t *b){
    for(unsigned i=0;i<FLUX_THEME_DESIGN_ROLE_COUNT;i++)
        c[i]=(uint16_t)((uint16_t)b[4+2*i]<<8|b[5+2*i]);
    return palette_valid(c);
}
int flux_theme_palette_decode(uint16_t out[FLUX_THEME_DESIGN_ROLE_COUNT],const uint8_t*b,unsigned n){
    if(!out||!b||n!=FLUX_PALETTE_ASSET_BYTES||
       b[0]!='F'||b[1]!='P'||b[2]!='A'||b[3]!='1'||!asset_crc(b,n))return 0;
    uint16_t c[FLUX_THEME_DESIGN_ROLE_COUNT];
    if(!decode_colors(c,b))return 0;
    for(unsigned i=0;i<FLUX_THEME_DESIGN_ROLE_COUNT;i++)out[i]=c[i];
    return 1;
}
void flux_theme_layout_default(flux_theme_layout_t *l){
    *l=(flux_theme_layout_t){3,{56,56},{2,2},{0}};
}
int flux_theme_design_decode(flux_theme_design_t *out,const uint8_t *b,unsigned n){
    if(!out||!b)return 0;
    flux_theme_design_t d;
    flux_theme_layout_default(&d.layout);
    if(n==FLUX_PALETTE_ASSET_BYTES){
        if(!flux_theme_palette_decode(d.colors,b,n))return 0;
    }else{
        if(n!=FLUX_LAYOUT_ASSET_BYTES||b[0]!='F'||b[1]!='P'||b[2]!='L'||b[3]!='1'||
           !asset_crc(b,n)||!decode_colors(d.colors,b))return 0;
        d.layout.flags=b[18];
        if(d.layout.flags>3)return 0;
        unsigned visible=d.layout.flags;
        for(unsigned i=0;i<2;i++){
            unsigned x=b[19+i],f=b[21+i];
            if((f!=1&&f!=2)||x<24||x>(f==2?56u:84u))return 0;
            d.layout.x[i]=(uint8_t)x;d.layout.font[i]=(uint8_t)f;
        }
        for(unsigned i=0;i<8;i++){
            if(b[23+i]&1u)return 0;
            visible|=b[23+i];d.layout.marker[i]=b[23+i];
        }
        if(!visible)return 0;
    }
    *out=d;
    return 1;
}
int flux_theme_custom_set(const uint16_t c[FLUX_THEME_DESIGN_ROLE_COUNT]) {
    if (!palette_valid(c)) return 0;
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
