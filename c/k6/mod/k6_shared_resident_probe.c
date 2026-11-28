/* Experimental offline link probe: real main-RAM service, real battery
 * observation, no API27 dispatch, no UI, SPI, LED or standby control.
 * Never include in production packs until full host integration qualifies.
 * SPDX-License-Identifier: MIT */
#include "k6_shared_host_events.h"
k6ss_bus_t K6_SHARED_RESIDENT;
static uint32_t sample_clock, episode;
static uint8_t consecutive_low, latched;
int k6_shared_probe_init(void) {
  sample_clock=episode=0;
  consecutive_low=latched=0;
  return k6ss_init(&K6_SHARED_RESIDENT,0,0);
}
/* Nominal 500 ms sample time, not wall-clock; probe only. Zero bars is the
 * existing host's calibrated battery classification. Three samples prevent
 * a single instantaneous ADC dip from publishing a warning. */
int k6_shared_probe_battery(unsigned bars) {
  uint32_t seq;
  sample_clock+=500;
  if(bars>4)return -1;
  if(bars) {consecutive_low=latched=0;return 0;}
  if(consecutive_low<3)consecutive_low++;
  if(consecutive_low<3 || latched)return 0;
  latched=1;
  if(++episode==0)episode=1;
  return k6ss_publish_host_event(&K6_SHARED_RESIDENT,sample_clock,
                                  K6HE_LOW_BATTERY,episode,&seq)==0?1:0;
}
