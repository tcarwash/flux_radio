/* Emulator-only API27 C/Rust resident ownership contract probe.

   No RF, SPI writes, PTT, or external radio dependencies. This deliberately
   uses the normal module loader/ABI and checks the six-tail API27 v1 shape;
   only the safe mailbox callbacks are exercised. Source MUST NOT ship in a
   default radio pack. SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 27
#define K6_MODE_REGISTRY 1
#define K6_PACKET_MAILBOX 1
#include "../k6_mod.h"
K6_MODULE_NAME("API27 AUDIT");

int k6_main(const k6_api_t *api) {
  uint32_t generation = 0xffffu, state = 0xffffu;
  int32_t result = -321;
  uint8_t out[16];
  uint16_t mode = 0;
  unsigned len = 0;
  static const uint8_t msg[] = {'A', 'P', 'I', '2', '7'};
  unsigned i;

  /* API29 dev-radio builds use different tail slots. Never call by >=. */
  if (!api || api->level != 27 || api->mb_version != 1u)
    return -1;
  if (!api->stage_packet || !api->poll_result || !api->take_rx ||
      !api->claim_packet || !api->complete_packet || !api->publish_rx)
    return -2;
  if (api->poll_result(&generation, &state, &result) != 0 ||
      generation != 0u || state != 0u || result != 0)
    return -3;
  if (api->stage_packet(0x0200u, msg, sizeof msg) != -9)
    return -4; /* this is not the verified TNC foreground */
  if (api->publish_rx(0x0200u, msg, sizeof msg) != 0)
    return -5;
  if (api->take_rx(out, sizeof out, &mode, &len) != 0 ||
      mode != 0x0200u || len != sizeof msg)
    return -6;
  for (i = 0; i < sizeof msg; ++i)
    if (out[i] != msg[i]) return -7;
  if (api->take_rx(out, sizeof out, &mode, &len) != -11)
    return -8; /* consumed generations cannot replay */
  if (api->poll_result(&generation, &state, &result) != 0 ||
      generation != 0u || state != 0u)
    return -9;
  api->say("API27 probe passed");
  return 27;
}
