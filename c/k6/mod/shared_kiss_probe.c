/* Simulator fixture for UART ownership and binary KISS framing. */
#define K6_MODULE_LEVEL 14
#include "../k6_mod.h"
K6_MODULE_NAME("KISS PROBE");

int k6_main(const k6_api_t *api) {
  static const uint8_t frame[] = {0xC0, 0x00, 0xDB, 0xC0};
  uint32_t until;
  int byte = -1;
  if (api->level < 14) return -1;
  api->say("KISS probe waiting");
  if (api->kiss_mode(1) < 0) return -1;
  until = api->ms() + 1000;
  while (api->ms() < until) {
    byte = api->serial_read();
    if (byte >= 0) break;
    api->delay_us(1000);
  }
  if (byte != 0xDB) {
    api->kiss_mode(0);
    return -2;
  }
  if (api->serial_write(frame, sizeof(frame)) < 0) {
    api->kiss_mode(0);
    return -3;
  }
  api->kiss_mode(0);
  api->say("KISS probe received");
  return 0;
}
