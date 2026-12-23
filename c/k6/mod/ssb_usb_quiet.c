/* SSB USB with hiss suppression (ssb_live_dn.h), for a quiet voice. A module slot has no room for that and the menu
 * screen, so this one works from PTT in USB mode only. SPDX-License-Identifier: MIT */
#define K6_MODULE_OPT z
#define SL_DENOISE 1
#define SL_DEEPER 10
/* The noise ceiling for the built-in mic, whose hiss seems louder than the cable input's. */
#define DN_MOST (60 * 256)
#define SL_MENU 0
#ifndef UU_FAKE
#define SL_REPORT 0
#endif
#include "ssb_usb.c"
