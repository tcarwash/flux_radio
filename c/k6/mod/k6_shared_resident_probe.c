/* Experimental opt-in C owner for the API27 packet/notification resident.
 * Samples native battery state and observes failed TX completions. No
 * LCD, LED, SPI, GPIO, TX, serial or power control in this C unit.
 * Not enabled in normal packs or hardware-qualified for field use.
 * SPDX-License-Identifier: MIT */
#include "k6_shared_host_events.h"
k6ss_bus_t K6_SHARED_RESIDENT;
static uint32_t sample_clock, episode;
static uint8_t consecutive_low, latched;
/* One notification attempt per actual finished-and-failed TX generation.
 * Do not take a reason, text, or arbitrary packet from an external module. */
static uint32_t observed_failed_generation;
int k6_shared_probe_init(void) {
  sample_clock=episode=observed_failed_generation=0;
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
/* Called from the normal main loop AFTER API27 dispatch has returned.
 * The resident owns the TX result state; this never retries a TX and
 * cannot interpret text, RF, or a module-supplied event reason. */
int k6_shared_probe_packet_failure(void) {
  const k6mb_slot_t *t=&K6_SHARED_RESIDENT.packets.tx;
  uint32_t seq;
  if(!t->generation || t->generation==observed_failed_generation ||
     (t->state!=K6MB_FAILED &&
      !(t->state==K6MB_COMPLETE && t->result!=K6MB_TX_SENT)))return 0;
  observed_failed_generation=t->generation;
  return k6ss_report_packet_result(&K6_SHARED_RESIDENT,sample_clock,&seq)
           ==K6SN_OK?1:0;
}

/* Share this TU's k6sn_publish implementation rather than duplicating the
 * resident notification queue logic in a second diagnostic object. */
#ifdef K6_INBOX_SERIAL_TEST
#include "k6_inbox_serial_test.c"
#endif
