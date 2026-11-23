/* TX16N v16: v15 timing plus a known 16-symbol marker before N0CALL73. */
#define K6_MODULE_LEVEL 3
#define TX16N_BENCH_ENABLE 1
#define TX16N_RF_ENABLE 1
#define TX16N_FIXTURE_ACK 1
#define TX16N_WATCHDOG_ACK 1
#define TX16N_HZ 433500000u
#define TX16N_SYMBOL_US 2915u
#define TX16N_POSTAMBLE 1
#define TX16N_PAYLOAD_N0CALL73 1
#define TX16N_SYNC_TRAIN 1
#include "tx16n_polsrc_payload.c"
