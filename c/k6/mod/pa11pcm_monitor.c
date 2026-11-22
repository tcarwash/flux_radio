/* Experimental RX-only PA11 with reversible FD6818B monitor routing.
   Unlike standard pa11pcm, this temporarily writes the chip's AF and
   squelch registers, restoring all of them and GPIO on every exit.
   Never transmits, retunes, or touches flash. SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#define PA11_PCM_MONITOR 1
#define PA11_PCM_DROP 3072u
#include "pa11pcm.c"
