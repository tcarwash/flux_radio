/* SURF <-> close-in IQ view, Scan-owned API33. SPDX-License-Identifier: MIT */
#ifndef K6_SURF_SCAN_H
#define K6_SURF_SCAN_H
#include "k6_mod.h"
#include "if_scan.h"
#include "../common/flux_surf_peaks.h"
/* SURF navigation: responsive taps, a pause before repeating, then
 * progressively faster sustained tuning. No floating point or division. */
static inline unsigned km_surf_quiet_floor(unsigned mean){
 return mean ? mean-1u : 0u;
}
static inline unsigned km_surf_nav_period(uint32_t held_ms){
 return held_ms>=2600u?45u:held_ms>=1100u?70u:120u;
}
static inline unsigned km_surf_nav_step(uint32_t held_ms){
 return held_ms>=2600u?5u:held_ms>=1100u?2u:1u;
}
/* Fixed per-bin reference: preserve 8 counts of idle texture while
 * exposing positive energy above the quiet channel's own RF bin. */
static inline unsigned km_surf_equalized_level(unsigned observed,unsigned reference){
 int v=8+(int)observed-(int)reference;
 return (unsigned)(v<0?0:v>63?63:v);
}
/* API33 host state and all 128 remembered peaks occupy the beginning
 * of scratch. The host build must assert this shared layout contract. */
#define KM_SURF_HOST_RESERVE 2880u
typedef flux_surf_peak_t km_surf_peak_t;
typedef struct {
 uint32_t hz,step,lo,hi,home,timeout_ms,zoom;
 const uint32_t *repeaters;uint32_t nrepeaters;
 const km_surf_peak_t *peaks;uint32_t npeaks;
} km_surf_zoom_t;
typedef int (*km_surf_zoom_fn)(const k6_api_t *api,km_surf_zoom_t *ctx);
#endif
