/* Explicitly armed bench probe: TX is briefly keyed at LOW power
   before the PA is disabled, then only MICIN ADC/filter state is
   exercised with RF PA OFF. Never repeat unattended; not a modem. */
#define K6_MODULE_LEVEL 26
#define MICIN_STATE_TX 1
#define MICIN_STATE_BENCH_ACK 1
#include "txmicstate.c"
