/* Emulator-only Bell 202 AFSK 128-bit burst under virtual UART IRQ load.
 * Real transmitter safety is NOT validated by this Cortex-M0 simulator.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 13
#include "../k6_mod.h"
K6_MODULE_NAME("AFSK BURST");
int k6_main(const k6_api_t *api) {
  /* Deterministic alternating/modulated pattern with dense transitions. */
  static const uint8_t bits[16] = {
    0x96, 0x69, 0x00, 0xff, 0x55, 0xaa, 0xc3, 0x3c,
    0x7e, 0xe7, 0x12, 0x48, 0x81, 0x18, 0x0f, 0xf0
  };
  int result;
  if (!api || api->level < 13u) return -1;
  api->tune(144390000u, 1);
  if (api->tx_on(1500u) != 0) return -2;
  result = api->afsk_tx_send(bits, 128u);
  api->tx_off();  /* always unkey after a bounded callback */
  if (result != 0) return -3;
  api->say("AFSK burst complete");
  return 0;
}
