/* Shared FD6818B receive-only GP0 snapshot engine.
 * Caller owns receiver routing, clocks, DMA1/TIM17 lease, and restoration.
 * Capture stops DMA/TIM17 on every return. No serial/LCD during acquisition.
 * SPDX-License-Identifier: MIT */
#ifndef K6_IF_SNAPSHOT_H
#define K6_IF_SNAPSHOT_H
#include <stdint.h>
#include "if_spectrum.h"
#define K6_IF_SNAPSHOT_RING 2048u
typedef struct {
 uint32_t ring[K6_IF_SNAPSHOT_RING/4];
 k6_complex16_t fft[K6_FFT_N];
} k6_if_snapshot_t;
/* 0 success, -1 DMA/timing loss, -2 power off, -3 invalid arguments.
 * step is mixer phase increment per 96 MHz timer tick; rate in samples/s.
 * This low-level routine requires an exclusive hardware lease. */
int k6_if_snapshot_capture(k6_if_snapshot_t *s,unsigned ratio,uint32_t step,uint32_t *rate);
#endif
