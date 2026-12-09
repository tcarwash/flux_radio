/* Receive-only fixed-point spectrum primitive. SPDX-License-Identifier: MIT */
#ifndef K6_IF_SPECTRUM_H
#define K6_IF_SPECTRUM_H
#include <stdint.h>
#define K6_FFT_N 128
typedef struct { int16_t i,q; } k6_complex16_t;
/* In-place Hann window and FFT, natural order, scaled by 1/128.
 * No allocations. Input must be a contiguous gap-free complex block. */
/* Raise weak input into the fixed-point dynamic range before FFT.
 * Return the applied binary gain (power gain is 2*shift). */
unsigned k6_if_fft_scale(k6_complex16_t x[K6_FFT_N]);
void k6_if_fft(k6_complex16_t x[K6_FFT_N]);
uint32_t k6_if_power(k6_complex16_t x);
#endif
