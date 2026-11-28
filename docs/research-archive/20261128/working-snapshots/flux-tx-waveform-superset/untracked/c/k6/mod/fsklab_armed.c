/* Flux isolated, owner-authorized RF bench wrapper: 433.500 MHz dummy load.
 * Independent TIM14 TX watchdog and bounded API-3 TX, no persistent beacon.
 * The original module is kept inert by default. Research-only. */
#define K6_MODULE_LEVEL 3
#define FSK_LAB_ENABLE 1
#define FSK_LAB_FIXTURE_ACK 1
#define FSK_LAB_WATCHDOG_ACK 1
#include "fsklab.c"
