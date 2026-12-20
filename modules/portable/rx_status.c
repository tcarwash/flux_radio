/* One portable receive-only module, built into K6M (ARMv6-M) or U2M
 * (ARMv7E-M). Native module entrypoint and RX identity binding are
 * target-specific adapters; the user-facing report uses generic
 * Flux services rather than raw chip registers.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#include "../../c/common/flux_module_port.h"
#include "../../c/common/flux_module_rx.h"

/* ABI prefixes share reporting/clock transport; backend diagnostic
 * identity and loader ABI stay explicitly target-scoped. */
static char *hex32(char *p, uint32_t v, unsigned digits) {
  while (digits--) *p++ = "0123456789abcdef"[(v >> (digits * 4u)) & 15u];
  return p;
}
static int rx_status(const radio_api_t *a) {
  if (!a || !a->say || !a->rx_hz) return -1;
  flux_rx_hal_t rx;
  if (!flux_module_rx_bind(a,&rx,FLUX_RX_ID)) return -1;
  const uint16_t chip=rx.device_id(rx.ctx);
  char line[40], *p = line;
  const char *label = "Flux RX ";
  while (*label) *p++ = *label++;
  p = hex32(p, a->rx_hz(), 8);
  label = " chip ";
  while (*label) *p++ = *label++;
  p = hex32(p, chip, 4);
  *p = 0;
  a->say(line);
  return (int)chip;
}
FLUX_PORTABLE_MODULE(rx_status)
