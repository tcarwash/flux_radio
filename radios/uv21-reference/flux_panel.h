/* Immediate RGB565 drawing, no framebuffer. SPDX-License-Identifier: MIT */
#ifndef FLUX_UV21_PANEL_H
#define FLUX_UV21_PANEL_H
#include "../../../c/common/flux_display.h"
#include "../../../c/common/flux_scan_history.h"
#include "../../../c/common/flux_theme.h"
extern const flux_display_caps_t flux_uv21_display;
extern const flux_display_ops_t flux_uv21_panel;
/* Read-only catalog snapshot valid until the arena is reused. */
#define FLUX_CATALOG_NAME 12u
int flux_uv21_catalog_ids(const uint8_t **ids,const char **names);
/* Queue a stored-module request; the arena owner must return before execution. */
int flux_uv21_catalog_request(unsigned id);
int flux_uv21_catalog_requested(void);
int flux_uv21_catalog_result(void);
/* Lowest-ID object with given four-byte magic; 1 found, 0 absent, -1 invalid directory.
 * No reserved ID and no persistent writes. */
typedef struct {uint32_t addr,len;} flux_uv21_object_t;
int flux_uv21_object_find(flux_uv21_object_t *object,const char magic[4]);
int flux_uv21_object_read(void *ctx,uint32_t off,void *out,unsigned n);
/* Fixed-size validated asset enumeration in the foreground arena. */
unsigned flux_uv21_asset_next(unsigned id,int direction,unsigned size,
    int (*decode)(void *,const uint8_t *,unsigned),void *out);
/* Browse valid FPA1 / FPL1 assets; 255 means none. Initial selection uses id=255. */
unsigned flux_uv21_palette_next(unsigned id,int direction,flux_theme_design_t *design);
/* Private band-scan scratch, while foreground owns the arena. Low arena
 * contains storage read workspace OR spectrum workspace, not both.
 * Keep the UART line at the very top untouched. Both owners assert bounds. */
#define FLUX_UV21_BAND_SCRATCH_OFFSET 8192u
/* Read lowest valid matching history before scan acquires low arena; no writes. */
unsigned flux_uv21_history_load(flux_smart_scan_t *,const flux_scan_key_t *,unsigned);
extern uint8_t flux_ui_foreground,flux_ui_snapshot;
void flux_uv21_live_session(uint32_t hz);
void flux_uv21_status(uint32_t hz);
uint32_t flux_uv21_home(uint32_t hz);
#endif
