/* Cooperative display scheduler and native packed tile raster. SPDX-License-Identifier: MIT */
#ifndef FLUX_REFRESH_H
#define FLUX_REFRESH_H
#include "flux_display.h"

#define FLUX_REFRESH_MAX_BANDS 256u
typedef struct {
    flux_display_caps_t caps;
    uint16_t rows, bands, cursor, pending;
    uint8_t dirty[FLUX_REFRESH_MAX_BANDS/8];
} flux_refresh_t;

/* Row-major tile buffer, full display width. Mono: MSB first; gray4: high
 * nibble first; RGB565: little endian. Rows are individually byte padded.
 * Board adapters convert to controller page order / wire endianness. */
typedef struct {
    flux_display_caps_t caps;
    flux_rect_t region;
    uint8_t *data;
    uint32_t stride;
} flux_tile_t;
uint32_t flux_tile_stride(const flux_display_caps_t *);
uint32_t flux_tile_bytes(const flux_display_caps_t *, uint16_t rows);
int flux_tile_init(flux_tile_t *, const flux_display_caps_t *, flux_rect_t,
                   uint8_t *, uint32_t bytes);
int flux_tile_fill(flux_tile_t *, flux_rect_t, uint16_t native_color);
int flux_tile_pixel(flux_tile_t *, uint16_t x, uint16_t y, uint16_t native_color);

/* All calls are serialized by the caller (not ISR/thread safe). Invalidation
 * coalesces per band, and the cursor provides round-robin fairness. */
int flux_refresh_init(flux_refresh_t *, const flux_display_caps_t *, uint16_t tile_rows);
int flux_refresh_dirty(flux_refresh_t *, flux_rect_t);
void flux_refresh_all(flux_refresh_t *);

/* One synchronous, bounded render+transfer per callback. No buffer ownership
 * survives return. Callback may invalidate bands (including its own).
 * A negative result leaves that band dirty for retry.
 * now_us must be a monotonic wrapping uint32 microsecond counter. worst_us
 * includes render AND transfer; never start a tile without that much budget.
 * A violated estimate is detected after return; no synchronous call can be
 * preempted by this scheduler. A zero/invalid budget performs no work. */
typedef uint32_t (*flux_refresh_clock_fn)(void *);
typedef int (*flux_refresh_tile_fn)(void *, flux_rect_t);
typedef struct {
    uint16_t tiles;
    uint8_t overrun;
    int error;
    uint32_t elapsed_us;
} flux_refresh_result_t;
flux_refresh_result_t flux_refresh_step(flux_refresh_t *, uint32_t budget_us,
    uint32_t worst_us, uint16_t max_tiles, flux_refresh_clock_fn,
    flux_refresh_tile_fn, void *ctx);
#endif
