/* Simulator fixture for the host-owned, guarded Bell 202 AFSK service.
   Transmits eight known bits at the tuned frequency, then immediately unkeys. */
#define K6_MODULE_LEVEL 13
#include "../k6_mod.h"
K6_MODULE_NAME("AFSK PROBE");

int k6_main(const k6_api_t *api) {
  static const uint8_t bits[] = {0x96};
  api->say("AFSK probe enter");
  if (api->level < 13) return -1;
  api->tune(144390000u, 1);
  if (api->tx_on(3000) != 0) {
    api->say("AFSK probe key denied");
    return -2;
  }
  if (api->afsk_tx_send(bits, 8) != 0) {
    api->tx_off();
    return -3;
  }
  api->tx_off();
  return 0;
}
