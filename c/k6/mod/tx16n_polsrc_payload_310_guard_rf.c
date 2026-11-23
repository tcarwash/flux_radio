/* Frozen TX16N v12 310 bit/s EAGER payload with one 1-bit stop symbol. */
#define K6_MODULE_LEVEL 3
#define TX16N_BENCH_ENABLE 1
#define TX16N_RF_ENABLE 1
#define TX16N_FIXTURE_ACK 1
#define TX16N_WATCHDOG_ACK 1
#define TX16N_HZ 433500000u
#define TX16N_SYMBOL_US 3020u
#define TX16N_POSTAMBLE 1
#include "tx16n_polsrc_payload.c"
