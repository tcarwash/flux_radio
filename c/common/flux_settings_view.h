/* Portable stored value presentation. No RF, flash or display callbacks. */
#ifndef FLUX_SETTINGS_VIEW_H
#define FLUX_SETTINGS_VIEW_H
#include <stdint.h>
#include "flux_settings_schema.h"
#define FLUX_SETTINGS_VALUE_BYTES 32
/* id is a stable FLUX_SETTING_* ID. v and aux hold canonical values:
 * Step/Rtone use aux for resolved units; TxPr aux indicates extra-low support;
 * BattCal aux is centivolts; Rx/TxCts aux=0 off,1 CTCSS tenths of Hz,
 * 2 DCS normal,3 inverted (v is raw octal code); coordinates use 1e-5 deg,
 * INT32_MAX unset; ChipId uses low 16 bits; Reset aux is confirmation state.
 * Caller supplies 32 bytes. Returns length, not NUL-terminated, or -1.
 * Dynamic labels (theme, key assignments, symbol, about, stored text) remain
 * backend values, not interpreted pointers. */
int flux_settings_format(unsigned id,int32_t v,uint32_t aux,char out[FLUX_SETTINGS_VALUE_BYTES]);
#endif
