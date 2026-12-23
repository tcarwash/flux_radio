/* Portable, allocation-free radio UI widgets. SPDX-License-Identifier: MIT */
#ifndef FLUX_WIDGETS_H
#define FLUX_WIDGETS_H
#include "flux_display.h"
#include "flux_station_presence.h"

/* Optional font backend, independent of the legacy display ops layout.
 * Scale is an integer multiple of the profile's default cell size.
 * The backend must clip to rect and consume the string synchronously. */
typedef void (*flux_scaled_text_fn)(void *, flux_rect_t, const char *,
                                   uint16_t fg, uint16_t bg, uint8_t scale);
uint8_t flux_font_scale(const flux_display_caps_t *, flux_rect_t, const char *, uint8_t max_scale);

/* Intensities are normalized 0..255, NOT calibrated dBm or S-units.
 * Bins are ordered from lowest to highest frequency; caller owns memory.
 * When shrinking the horizontal axis, preserve narrow peaks using max pooling.
 * Waterfall row zero is newest; head indexes the newest physical ring row. */
typedef struct {
    const uint8_t *bins;
    uint16_t count;
} flux_spectrum_t;
typedef struct {
    const uint8_t *data;
    uint16_t bins, rows, stride, head;
    uint32_t bytes;
} flux_waterfall_t;

int flux_widget_meter(const flux_display_caps_t *, const flux_display_ops_t *,
                      flux_rect_t, uint8_t level);
int flux_widget_spectrum(const flux_display_caps_t *, const flux_display_ops_t *,
                         flux_rect_t, const flux_spectrum_t *);
int flux_widget_waterfall(const flux_display_caps_t *, const flux_display_ops_t *,
                          flux_rect_t, const flux_waterfall_t *);
uint16_t flux_waterfall_color(const flux_display_caps_t *, uint8_t intensity);

/* Render into an existing display backend; present exactly once.
 * On small screens detail degrades to text/meter, then disappears.
 * On expanded screens the signal panel may contain spectrum and waterfall.
 * Optional inputs may be NULL; no fictitious measurements are generated. */
typedef struct {
    flux_status_view_t status;
    const flux_spectrum_t *spectrum;
    const flux_waterfall_t *waterfall;
    uint8_t meter_level, meter_valid;
} flux_dashboard_t;
typedef struct {
    flux_rect_t meter, spectrum, waterfall;
} flux_signal_layout_t;
int flux_signal_layout(const flux_display_caps_t *, flux_signal_layout_t *);
int flux_dashboard_draw(const flux_display_caps_t *, const flux_display_ops_t *,
                        flux_scaled_text_fn, const flux_dashboard_t *);
/* Dedicated spectrum view reserves only header/footer; usable on compact panels.
 * Does not change tuning, sample history or RF state. */
int flux_scan_draw(const flux_display_caps_t *, const flux_display_ops_t *,
                   const flux_dashboard_t *);
/* Historical station widget: explicitly "HEARD", never current speaker.
 * No live identity inferred from RSSI; NULL/stale data shows unavailable. */
int flux_widget_last_heard(const flux_display_caps_t *,const flux_display_ops_t *,
                          flux_rect_t,const flux_presence_entry_t *,uint32_t now);
#endif
