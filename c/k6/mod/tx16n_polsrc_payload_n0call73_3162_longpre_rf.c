/* TX16N v20: v19 2962us source with a 48-symbol timing preamble. */
#define K6_MODULE_LEVEL 3
#define TX16N_BENCH_ENABLE 1
#define TX16N_RF_ENABLE 1
#define TX16N_FIXTURE_ACK 1
#define TX16N_WATCHDOG_ACK 1
#define TX16N_HZ 433500000u
#define TX16N_SYMBOL_US 2962u
#define TX16N_POSTAMBLE 1
#define TX16N_PAYLOAD_N0CALL73 1
#define TX16N_EXTENDED_PREAMBLE 1
#include "tx16n_polsrc_payload.c"
