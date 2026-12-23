/* Portable receive-only, RSSI-based audio squelch.
 * Debounced and hysteretic to prevent AF amplifier chatter at weak signals.
 * Not CTCSS/DCS, modulation decode, signal classification or calibrated RSSI.
 * No RF writes, dynamic allocation or wall-clock dependency.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_RX_SQUELCH_H
#define FLUX_RX_SQUELCH_H
#include <stdint.h>

typedef struct {
    int16_t open_dbm;
    int16_t close_dbm;
    uint8_t is_open;
    uint8_t above;
    uint8_t below;
} flux_rx_squelch_t;

/* Returns 1 on success, 0 on invalid threshold/hysteresis. Starts CLOSED. */
int flux_rx_squelch_init(flux_rx_squelch_t *s, int open_dbm,
                         unsigned hysteresis_db);
/* Reset when retuned, scanning, handing off, or changing the threshold. */
void flux_rx_squelch_reset(flux_rx_squelch_t *s);

/* One sample every ~300 ms. Two consecutive highs open; three consecutive
 * lows close. Returns +1 for opening, -1 for closing, 0 for no transition.
 * Clients must apply the result using their existing safe speaker/AF driver.
 * Invalid/absurd readings cannot force the speaker open. */
int flux_rx_squelch_sample(flux_rx_squelch_t *s, int rssi_dbm);
#endif
