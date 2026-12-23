/* Written by sim/k6if/ssb_rx_model.py. SPDX-License-Identifier: MIT */
#ifndef SSB_RX_FILTERS_H
#define SSB_RX_FILTERS_H
#define SR_N1 36u
static const int16_t sr_h1[18] = {
  19, 46, 82, 109, 101, 31, -115, -322, -536, -666, -601, -244,
  453, 1457, 2647, 3829, 4782, 5315};
#define SR_N2 80u
static const int16_t sr_h2[40] = {
  0, 19, 30, 24, -6, -38, -35, 11, 62, 57, -17, -95,
  -86, 27, 143, 125, -43, -207, -174, 68, 294, 237, -107, -414,
  -319, 168, 583, 429, -265, -839, -591, 433, 1276, 875, -781, -2248,
  -1591, 1937, 6930, 10557};
#endif
