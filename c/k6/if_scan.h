/* Scan-owned, caller-buffered receive snapshot service. SPDX-License-Identifier: MIT */
#ifndef K6_IF_SCAN_H
#define K6_IF_SCAN_H
#include "if_snapshot.h"
#include "k6_mod.h"
typedef struct {
 k6_if_snapshot_t snapshot;
 uint32_t rate;
 uint8_t levels[K6_FFT_N]; /* RF ascending, 3 dB/log2-power step, offset 24 */
} k6_if_scan_frame_t;
void k6_if_scan_levels(k6_complex16_t *x, uint8_t *levels);
/* Capture only; on success the DMA ring is retired and RF/clocks restored. */
int k6_if_scan_capture(const k6_api_t *api,k6_if_scan_frame_t *frame,unsigned ratio);
int k6_if_scan_frame(const k6_api_t *api,k6_if_scan_frame_t *frame,unsigned ratio);
#endif
