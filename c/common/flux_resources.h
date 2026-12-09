/* Allocation-free policy for optional display/scan buffers. SPDX-License-Identifier: MIT */
#ifndef FLUX_RESOURCES_H
#define FLUX_RESOURCES_H
#include <stdint.h>

#define FLUX_RESOURCE_SWEEP   1u
#define FLUX_RESOURCE_HISTORY 2u

typedef struct {
    uint32_t tile_bytes, trace_bytes, history_bytes, free_bytes;
    uint16_t tile_rows, history_rows;
    uint8_t display_ok, sweep_ok;
} flux_resource_plan_t;

/* Budget is the board's available RAM after a caller-chosen system reserve.
 * Priority: one display line, one trace (if requested), preferred tile,
 * then as much history as fits. No heap, no hidden allocation. */
int flux_resource_plan(uint32_t budget, uint32_t stride, uint16_t tile_rows,
                       uint16_t bins, uint16_t history_rows, unsigned features,
                       flux_resource_plan_t *out);
#endif
