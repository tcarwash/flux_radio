/* Experimental opt-in C owner for the API27 packet/notification resident.
 * Samples native battery state and observes failed TX completions. No
 * LCD, LED, SPI, GPIO, TX, serial or power control in this C unit.
 * Not enabled in normal packs or hardware-qualified for field use.
 * SPDX-License-Identifier: MIT */
#include "k6_shared_host_events.h"
#include "k6_rx_inbox_bridge.h"
#include "k6_notification_engine.h"
k6ss_bus_t K6_SHARED_RESIDENT;
/* Read-only desired pattern, not a second LED writer or a module API. */
unsigned k6_shared_notification_led(void) {
  return k6ne_led_choice(&K6_SHARED_RESIDENT.notifications);
}
static uint32_t sample_clock, episode;
static uint8_t consecutive_low, latched;
/* Coalesced trusted-host serial log events. The UART emitter is the main
 * firmware loop; this resident only records event codes, never raw RF text.
 * One bit per known trusted reason (1..8), no heap or second queue. */
static uint8_t serial_pending;
static uint16_t serial_radio_mode; /* last accepted mode, metadata only */
static void serial_event(unsigned reason, int rc) {
  unsigned facility,level;
  /* Serial warnings survive a full Inbox queue, but duplicates do not
   * create another serial log. */
  if ((rc==K6SN_OK || rc==K6SN_E_FULL) && reason>=1 && reason<=8 &&
      k6ne_host_class(reason,&facility,&level)==K6SN_OK &&
      (k6ne_route(facility,level)&K6NE_TO_SERIAL))
    serial_pending |= (uint8_t)(1u<<(reason-1));
}
uint32_t k6_shared_notify_serial_take(void) {
  unsigned reason,facility,level;
  for(reason=1;reason<=8;reason++) {
    if (!(serial_pending&(1u<<(reason-1)))) continue;
    serial_pending &= (uint8_t)~(1u<<(reason-1));
    if (k6ne_host_class(reason,&facility,&level)==K6SN_OK)
      return (facility<<24)|(level<<16)|reason;
  }
  if (serial_radio_mode) {
    unsigned mode=serial_radio_mode;
    serial_radio_mode=0;
    return (K6NE_F_RADIO<<24)|(K6NE_NOTICE<<16)|mode;
  }
  return 0;
}
/* Only accepted API27 RX frames create a safe metadata-only notice.
 * No packet byte is interpreted as text, sender, command or SYSTEM alarm.
 * This is a host-local service, not a new arbitrary module callback. */
int k6_shared_notice_radio_frame(uint16_t mode_id, uint32_t generation) {
  static const uint8_t msg[]="RX FRAME";
  uint32_t seq;
  if (!mode_id || mode_id==0xffffu || !generation ||
      !(k6ne_route(K6NE_F_RADIO,K6NE_NOTICE)&K6NE_TO_INBOX))
    return K6SN_E_INVALID;
  {
    int rc=k6sn_publish(&K6_SHARED_RESIDENT.notifications,sample_clock,
                        mode_id,K6SN_MODEM,K6SN_ACT_ACK,0,0,
                        msg,8,generation,3600000u,&seq);
    if (rc==K6SN_OK || rc==K6SN_E_FULL)
      serial_radio_mode=mode_id; /* no RF data ever enters serial log */
    return rc;
  }
}
/* Forward decoded APRS-1200 UI frames with valid ASCII info to K6SN_INBOX;
 * binary/unknown-mode frames fall back to the metadata-only RX FRAME notice. */
int k6_shared_notice_radio_frame_payload(uint16_t mode_id, uint32_t generation,
                                         const uint8_t *frame, unsigned len) {
  if (!mode_id || mode_id==0xffffu || !generation ||
      !(k6ne_route(K6NE_F_RADIO,K6NE_NOTICE)&K6NE_TO_INBOX))
    return K6SN_E_INVALID;
  if (frame && len && (mode_id==K6_MODE_ID_APRS_1200 || mode_id==K6_MODE_SOTTO)) {
    uint8_t callsign[8];
    const uint8_t *info=0;
    unsigned info_len=0;
    int ok=0;
    if (mode_id==K6_MODE_ID_APRS_1200) {
      ok=(k6rx_extract_ax25_aprs(frame,len,callsign,&info,&info_len)==0);
    } else {
      k6rx_extract_text_datagram(frame,len,callsign,&info,&info_len);
      ok=(callsign[0]!=0);
    }
    if (ok) {
      uint8_t preview[K6SN_TEXT_MAX];
      unsigned plen=k6rx_sanitize_preview(info,info_len,preview);
      if (plen>0u) {
        uint32_t seq;
        /* k6sn_publish validates callsign; pass NULL when empty. */
        const uint8_t *cs=callsign[0]?callsign:0;
        int rc=k6sn_publish(&K6_SHARED_RESIDENT.notifications,sample_clock,
                            mode_id,K6SN_INBOX,K6SN_ACT_OPEN,0,cs,
                            preview,plen,generation,3600000u,&seq);
        if (rc==K6SN_OK || rc==K6SN_E_FULL) serial_radio_mode=mode_id;
        return rc;
      }
    }
  }
  return k6_shared_notice_radio_frame(mode_id,generation);
}
/* One notification attempt per actual finished-and-failed TX generation.
 * Do not take a reason, text, or arbitrary packet from an external module. */
static uint32_t observed_failed_generation;
int k6_shared_probe_init(void) {
  sample_clock=episode=observed_failed_generation=0;
  serial_pending=consecutive_low=latched=0;
  serial_radio_mode=0;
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
  {
    int rc=k6ss_publish_host_event(&K6_SHARED_RESIDENT,sample_clock,
                                   K6HE_LOW_BATTERY,episode,&seq);
    serial_event(K6HE_LOW_BATTERY,rc);
    return rc==K6SN_OK?1:0;
  }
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
  {
    int rc=k6ss_report_packet_result(&K6_SHARED_RESIDENT,sample_clock,&seq);
    serial_event(K6HE_MODEM_FAILED,rc);
    return rc==K6SN_OK?1:0;
  }
}

/* Share this TU's k6sn_publish implementation rather than duplicating the
 * resident notification queue logic in a second diagnostic object. */
#ifdef K6_INBOX_SERIAL_TEST
#include "k6_inbox_serial_test.c"
#endif
