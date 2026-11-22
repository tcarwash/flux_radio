/* Receive-only long PA11 monitor capture for a full Bell 202 packet.
   8192 8-bit samples with W=180 yields about 0.9 seconds.
   Uses scratch RAM only. No PTT, RF retune, flash or resident service.
   Original pa11pcm_rf_monitor.c stays unchanged.
   SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#define PA11_PCM_MONITOR 1
#define PA11_PCM_RF_TRIGGER 1
#define PA11_RF_WAIT_MS 60000u
#define PA11_PCM_DROP 128u
#define PA11_PCM_N 8192u
#define PA11_PCM_W 180u
#define PA11_PCM_8BIT 1
#include "pa11pcm.c"
