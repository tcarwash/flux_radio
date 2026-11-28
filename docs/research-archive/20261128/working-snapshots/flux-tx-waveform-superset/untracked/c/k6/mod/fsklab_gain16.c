/* Isolated owner-authorized FD6818B native FSK deviation trial.
 * Test only at 433.500 MHz on 50-ohm load, guarded by independent TXDOG.
 * Uses the EXACT same generated 64-word 4800-bit/s vector as gain48. */
#define K6_MODULE_LEVEL 3
#define FSK_LAB_ENABLE 1
#define FSK_LAB_FIXTURE_ACK 1
#define FSK_LAB_WATCHDOG_ACK 1
#include "fsk_lab_vector.h"
#undef FSK_LAB_GAIN
#define FSK_LAB_GAIN 16u
#include "fsklab.c"
