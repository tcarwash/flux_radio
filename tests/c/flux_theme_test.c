/* No radio and no graphics framework required. SPDX-License-Identifier: MIT */
#include <assert.h>
#include <string.h>
#include "flux_theme.h"
#include "flux_widgets.h"
int main(void) {
    const flux_display_caps_t rgb = {128,160,FLUX_PIXEL_RGB565,6,10};
    const flux_display_caps_t mono = {128,64,FLUX_PIXEL_MONO1,6,10};
    const flux_display_caps_t gray = {96,64,FLUX_PIXEL_GRAY4,6,10};
    assert(flux_theme_current() == FLUX_THEME_DARK);
    assert(strcmp(flux_theme_name(0),"FLUX DARK")==0);
    assert(flux_display_color(&rgb,FLUX_UI_BG)==0x08c4);
    assert(flux_display_color(&rgb,FLUX_UI_ACCENT)==0x4e7b);
    assert(flux_waterfall_color(&rgb,0)==0x08c4);
    assert(flux_waterfall_color(&rgb,255)==0xffff);
    uint16_t backgrounds[FLUX_THEME_COUNT], accents[FLUX_THEME_COUNT];
    for(unsigned i=0;i<FLUX_THEME_COUNT;i++) {
        assert(flux_theme_select(i) && flux_theme_current()==i);
        assert(flux_theme_name(i) && *flux_theme_name(i));
        backgrounds[i]=flux_display_color(&rgb,FLUX_UI_BG);
        accents[i]=flux_display_color(&rgb,FLUX_UI_ACCENT);
        assert(backgrounds[i] != flux_display_color(&rgb,FLUX_UI_TEXT));
        assert(flux_display_color(&rgb,FLUX_UI_SELECTED_BG) !=
               flux_display_color(&rgb,FLUX_UI_SELECTED_TEXT));
        assert(flux_display_color(&rgb,FLUX_UI_RX) !=
               flux_display_color(&rgb,FLUX_UI_TX));
        assert(flux_waterfall_color(&rgb,0)!=flux_waterfall_color(&rgb,255));
        assert(flux_display_color(&mono,FLUX_UI_TEXT)==1);
        assert(flux_display_color(&mono,FLUX_UI_SELECTED_TEXT)==0);
        assert(flux_waterfall_color(&mono,127)==0);
        assert(flux_waterfall_color(&mono,128)==1);
        assert(flux_display_color(&gray,FLUX_UI_TEXT)==15);
        assert(flux_waterfall_color(&gray,240)==15);
    }
    for(unsigned i=0;i<FLUX_THEME_COUNT;i++)
      for(unsigned j=i+1;j<FLUX_THEME_COUNT;j++)
        assert(backgrounds[i]!=backgrounds[j] && accents[i]!=accents[j]);
    assert(!flux_theme_select(FLUX_THEME_COUNT));
    assert(!flux_theme_select(65535));
    assert(!flux_theme_name(FLUX_THEME_COUNT));
    assert(flux_theme_current()==FLUX_THEME_CONTRAST);
    assert(flux_display_color(&rgb,FLUX_UI_ROLE_COUNT)==0);
    /* A portable seven-role Designer palette overrides RGB565 only, while
     * source K6 mono, gray and native built-in palettes stay unchanged. */
    const uint16_t custom[FLUX_THEME_DESIGN_ROLE_COUNT]={
        0x2124,0xef7d,0x6ef9,0x84b0,0xfe60,0x7bef,0xf9c7};
    const uint32_t before=flux_theme_generation();
    assert(flux_theme_custom_set(custom));
    assert(flux_theme_custom_active());
    assert(flux_theme_generation()==before+1);
    assert(flux_theme_current()==FLUX_THEME_COUNT);
    assert(strcmp(flux_theme_name(FLUX_THEME_COUNT),"DESIGNER")==0);
    assert(flux_display_color(&rgb,FLUX_UI_BG)==custom[0]);
    assert(flux_display_color(&rgb,FLUX_UI_TEXT)==custom[1]);
    assert(flux_display_color(&rgb,FLUX_UI_ACCENT)==custom[2]);
    assert(flux_display_color(&rgb,FLUX_UI_MUTED)==custom[3]);
    assert(flux_display_color(&rgb,FLUX_UI_RX)==custom[4]);
    assert(flux_display_color(&rgb,FLUX_UI_TX)==custom[6]);
    assert(flux_display_color(&rgb,FLUX_UI_WARNING)==custom[6]);
    assert(flux_display_color(&rgb,FLUX_UI_SELECTED_BG)==custom[2]);
    assert(flux_display_color(&rgb,FLUX_UI_SELECTED_TEXT)==custom[0]);
    assert(flux_waterfall_color(&rgb,0)==custom[0]);
    assert(flux_waterfall_color(&rgb,255)==custom[5]);
    assert(flux_display_color(&mono,FLUX_UI_BG)==0);
    assert(flux_display_color(&gray,FLUX_UI_TEXT)==15);
    assert(!flux_theme_custom_set(0));
    uint16_t bad[FLUX_THEME_DESIGN_ROLE_COUNT];
    memcpy(bad,custom,sizeof bad);bad[1]=bad[0];
    assert(!flux_theme_custom_set(bad));
    assert(flux_theme_custom_active() && flux_display_color(&rgb,FLUX_UI_BG)==custom[0]);
    flux_theme_custom_reset();
    assert(!flux_theme_custom_active());
    assert(flux_theme_generation()==before+2);
    assert(flux_theme_current()==FLUX_THEME_CONTRAST);
    assert(flux_theme_select(FLUX_THEME_DARK));
    assert(flux_display_color(&rgb,FLUX_UI_BG)==0x08c4);
    return 0;
}
