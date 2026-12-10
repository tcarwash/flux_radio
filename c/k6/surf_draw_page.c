/* Page 22 uses the exact resident renderer and state ABI; no separate UI. */
#define K6_SCAN_DSP_HOST 1
#define K6_SURF_DRAW_PAGE_CODE 1
#define K6_MODULE_LEVEL 34
#include "mod/surf.c"
__attribute__((section(".kp_tab"),used)) const uintptr_t kp_tab[]={0x0116504bu,(uintptr_t)kp_tab,(uintptr_t)draw};
