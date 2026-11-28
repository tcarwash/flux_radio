/* Guarded 44-symbol, 300 baud, 8-level frequency-DAC proof over native
 * 4800-bit/s FD6818B 2-FSK. Fixed 433.500 MHz bench dummy load only.
 * The C lab's physical interlocks/cleanup remain in force. */
#define K6_MODULE_LEVEL 3
#define FSK_LAB_ENABLE 1
#define FSK_LAB_FIXTURE_ACK 1
#define FSK_LAB_WATCHDOG_ACK 1
#include "fsk_pdm300_vector.h"
#define FLUX_FSK_LAB_VECTOR_H 1
#include "fsklab.c"
