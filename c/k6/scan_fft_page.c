/* System page 21, pure fixed-point FFT after DMA release. SPDX-License-Identifier: MIT */
#include "if_scan.h"
#include "kp.h"
/* Explicit C ABI: caller supplies the disjoint complex block and output. */
__attribute__((section(".kp_tab"),used)) const uintptr_t kp_tab[]={
  0x0115504bu,(uintptr_t)kp_tab,(uintptr_t)k6_if_scan_levels
};
