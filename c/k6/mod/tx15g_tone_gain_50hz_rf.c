/* Frozen TX-15G v4 conducted-RF configuration: 50 gain writes per second. */
#define K6_MODULE_LEVEL 3
#define TX15G_BENCH_ENABLE 1
#define TX15G_RF_ENABLE 1
#define TX15G_FIXTURE_ACK 1
#define TX15G_WATCHDOG_ACK 1
#define TX15G_HZ 433500000u
#define TX15G_EVENT_US 20000u
#include "tx15g_tone_gain.c"
