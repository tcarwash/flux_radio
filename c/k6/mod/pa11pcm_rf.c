/* On-device, RSSI-triggered PA11 receive PCM; RAM-only, no TX or FD writes.
   The module prints "pa11wait armed" after establishing RF baseline,
   then waits at most 12 s for +10 dB carrier before PCM capture.
   SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#define PA11_PCM_DROP 3072u
#define PA11_PCM_RF_TRIGGER 1
#include "pa11pcm.c"
