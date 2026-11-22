/* RF RSSI-triggered Bell 202 receive-audio research module.
   Temporarily forces FD6818B FM monitor audio independently of normal
   squelch, but only AFTER detecting a carrier. Restores registers and
   the PA11 + PB2 GPIO state on all normal/abort exits. RX ONLY.
   SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#define PA11_PCM_MONITOR 1
#define PA11_PCM_RF_TRIGGER 1
#define PA11_PCM_DROP 3072u
#include "pa11pcm.c"
