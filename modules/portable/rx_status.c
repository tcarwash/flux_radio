/* One portable receive-only module, built into K6M (ARMv6-M) or U2M
 * (ARMv7E-M). The only target-specific code is the entrypoint shim.
 * RX tuning/timing/reporting use the common radio_api_t prefix.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#include "../../c/common/flux_module_port.h"

/* The prefix is byte-for-byte compatible; the actual loader ABI isn't. */
static char *hex32(char *p, uint32_t v, unsigned digits) {
  while (digits--) *p++ = "0123456789abcdef"[(v >> (digits * 4u)) & 15u];
  return p;
}
static int rx_status(const radio_api_t *a) {
  if (!a || !a->say || !a->rx_hz || !a->fd_read) return -1;
  char line[40], *p = line;
  const char *label = "Flux RX ";
  while (*label) *p++ = *label++;
  p = hex32(p, a->rx_hz(), 8);
  label = " chip ";
  while (*label) *p++ = *label++;
  p = hex32(p, a->fd_read(0), 4);
  *p = 0;
  a->say(line);
  return (int)a->fd_read(0);
}
FLUX_PORTABLE_MODULE(rx_status)
