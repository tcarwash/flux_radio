/* SPDX-License-Identifier: MIT */
#include "flux_resources.h"

int flux_resource_plan(uint32_t budget, uint32_t stride, uint16_t tile_rows,
                       uint16_t bins, uint16_t history_rows, unsigned features,
                       flux_resource_plan_t *out)
{
    if (!out || !stride || !tile_rows || !bins ||
        (features & ~(FLUX_RESOURCE_SWEEP | FLUX_RESOURCE_HISTORY))) return 0;
    *out = (flux_resource_plan_t){0};
    out->free_bytes = budget;
    if (budget < stride) return 1;
    out->display_ok = 1;
    out->tile_rows = 1;
    out->tile_bytes = stride;
    budget -= stride;
    if ((features & FLUX_RESOURCE_SWEEP) && budget >= bins) {
        out->sweep_ok = 1;
        out->trace_bytes = bins;
        budget -= bins;
    }
    uint32_t extra = budget / stride;
    if (extra > (uint32_t)tile_rows - 1u) extra = (uint32_t)tile_rows - 1u;
    out->tile_rows += (uint16_t)extra;
    out->tile_bytes += extra * stride;
    budget -= extra * stride;
    if (out->sweep_ok && (features & FLUX_RESOURCE_HISTORY)) {
        uint32_t rows = budget / bins;
        if (rows > history_rows) rows = history_rows;
        out->history_rows = (uint16_t)rows;
        out->history_bytes = rows * bins;
        budget -= out->history_bytes;
    }
    out->free_bytes = budget;
    return 1;
}
