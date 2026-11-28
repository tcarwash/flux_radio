/* Flux owner-authorized gain-21 native FSK deviation calibration.
 * Same 4800-bit/s 64-word vector, isolated dummy load and independent TXDOG. */
#define K6_MODULE_LEVEL 3
#define FSK_LAB_ENABLE 1
#define FSK_LAB_FIXTURE_ACK 1
#define FSK_LAB_WATCHDOG_ACK 1
#include "fsk_lab_vector.h"
#undef FSK_LAB_GAIN
#define FSK_LAB_GAIN 21u
#include "fsklab.c"
