/* Flux display-only standby/APO policy, fake-clock/Cortex-M0 friendly.
 * It never powers off, gates RX, keys RF, writes flash or touches hardware.
 * Manual physical switch-off remains handled by the established host path.
 * SPDX-License-Identifier: MIT */
#ifndef K6_STANDBY_POLICY_H
#define K6_STANDBY_POLICY_H
#include <stdint.h>
#define K6SD_FN static __attribute__((unused))
#define K6SD_AWAKE 0u
#define K6SD_DIM 1u
#define K6SD_DISPLAY_STANDBY 2u
#define K6SD_BUSY_TX (1u<<0)
#define K6SD_BUSY_PTT (1u<<1)
#define K6SD_BUSY_MODULE (1u<<2)
#define K6SD_BUSY_SERIAL (1u<<3)
#define K6SD_BUSY_RIGCTLD (1u<<4)
#define K6SD_BUSY_PACKET (1u<<5)
#define K6SD_BUSY_IQ (1u<<6)
#define K6SD_BUSY_INSTALL (1u<<7)
#define K6SD_ALL_BUSY 0xFFu
#define K6SD_DIM_AFTER_MS 30000u
#define K6SD_BAD_TIME 0x80000000u

typedef struct {
  uint32_t last_activity_ms;
  uint32_t last_poll_ms;
  uint32_t blockers;
  uint32_t deferred;
  uint32_t wakes;
  uint16_t idle_minutes; /* 0 off, else 5/15/30/60 */
  uint8_t phase;
  uint8_t initialized;
} k6sd_policy_t;

K6SD_FN int k6sd_valid_minutes(unsigned m) {
  return m==0 || m==5 || m==15 || m==30 || m==60;
}
K6SD_FN int k6sd_init(k6sd_policy_t *p, uint32_t now, unsigned minutes) {
  unsigned i;
  uint8_t *q=(uint8_t*)p;
  if (!p || !k6sd_valid_minutes(minutes)) return -1;
  for (i=0;i<sizeof(*p);i++) q[i]=0;
  p->idle_minutes=(uint16_t)minutes;
  p->last_activity_ms=now;
  p->last_poll_ms=now;
  p->initialized=1;
  return 0;
}
/* Only physical user actions or authenticated, explicitly admitted host
 * controls may wake the display. OTA packets do not call this function. */
K6SD_FN int k6sd_wake(k6sd_policy_t *p, uint32_t now,
                      unsigned local_or_authorized_control) {
  if (!p || !p->initialized) return -1;
  if (!local_or_authorized_control) return -2;
  p->last_activity_ms=now;
  p->last_poll_ms=now;
  p->phase=K6SD_AWAKE;
  p->wakes++;
  return 0;
}
K6SD_FN int k6sd_configure(k6sd_policy_t *p, uint32_t now, unsigned minutes,
                           unsigned local_or_authorized_control) {
  if (!p || !p->initialized || !k6sd_valid_minutes(minutes)) return -1;
  if (!local_or_authorized_control) return -2;
  p->idle_minutes=(uint16_t)minutes;
  return k6sd_wake(p,now,1);
}
/* Debounced safety occupancy: no display dim/sleep while any active module,
 * TX/PTT, serial transaction/rigctld, mailbox dispatch, IQ or install runs.
 * Release from a held blocker re-starts the idle timer; never immediately
 * blank the screen after a long-held serial connection. Normal RX continues
 * in display standby. An incoming modem packet must NOT call wake(). */
K6SD_FN unsigned k6sd_poll(k6sd_policy_t *p, uint32_t now, uint32_t blockers) {
  uint32_t delta;
  if (!p || !p->initialized) return K6SD_AWAKE;
  blockers &= K6SD_ALL_BUSY;
  delta=(uint32_t)(now-p->last_poll_ms);
  if (delta>=K6SD_BAD_TIME || (uint32_t)(now-p->last_activity_ms)>=K6SD_BAD_TIME) {
    p->last_activity_ms=now;
    p->last_poll_ms=now;
    p->blockers=blockers;
    p->phase=K6SD_AWAKE;
    return p->phase; /* ambiguous discontinuity: fail awake */
  }
  p->last_poll_ms=now;
  if (blockers || p->blockers) {
    if (blockers && !p->blockers &&
        (uint32_t)(now-p->last_activity_ms)>=K6SD_DIM_AFTER_MS) p->deferred++;
    p->last_activity_ms=now;
    p->blockers=blockers;
    p->phase=K6SD_AWAKE;
    return p->phase;
  }
  if (!p->idle_minutes) {p->phase=K6SD_AWAKE;return p->phase;}
  delta=(uint32_t)(now-p->last_activity_ms);
  if (delta>=(uint32_t)p->idle_minutes*60000u) p->phase=K6SD_DISPLAY_STANDBY;
  else if (delta>=K6SD_DIM_AFTER_MS) p->phase=K6SD_DIM;
  else p->phase=K6SD_AWAKE;
  return p->phase;
}
/* V1 deliberately exposes NO automatic power-off operation. Returning
 * display standby does not mean MCU sleep, battery current reduction, or
 * permission to power down a busy radio. Physical switch-off remains a
 * separate hardware path with its own TX-off and recovery guards. */
#endif
