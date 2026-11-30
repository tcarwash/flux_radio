/* Host-owned shared-services *prototype*.
 * Keeps the existing API27 packet mailbox bit-for-bit unchanged while adding
 * typed notification and display-standby policy in one owner structure.
 * Never creates globals, claims resident RAM, changes API level or performs
 * hardware I/O. Future integration needs an explicit ABI/size budget review.
 * SPDX-License-Identifier: MIT */
#ifndef K6_SHARED_SERVICES_H
#define K6_SHARED_SERVICES_H
#include "k6_packet_mailbox.h"
#include "k6_shared_notifications.h"
#include "k6_notification_engine.h"
#include "k6_standby_policy.h"

typedef struct {
  k6mb_bus_t packets;         /* existing host TX + RX, API27 unchanged */
  k6sn_box_t notifications;  /* system, modem, directed inbox, no exec */
  k6sd_policy_t standby;     /* display-only fake-clock policy */
  uint32_t rx_without_notice; /* accept RX even when notification shelf full */
} k6ss_bus_t;

K6MB_FN int k6ss_init(k6ss_bus_t *s,uint32_t now,unsigned minutes) {
  if (!s || !k6sd_valid_minutes(minutes)) return -1;
  k6mb_init(&s->packets);
  k6sn_init(&s->notifications);
  s->rx_without_notice=0;
  return k6sd_init(&s->standby,now,minutes);
}
/* The producer must supply an already decoded and validated text preview.
 * Nonprintable/binary packets can still enter the packet ring but MUST NOT
 * create a notification or be interpreted as an instruction. Result is split:
 * return is packet admission; notice_rc gets notification admission status.
 * The packet remains in RX storage even if notification quota is exhausted.
 * All messages from the RF/modem side are forced to kind INBOX, action OPEN;
 * they can never claim to be trusted SYSTEM/ERROR notices or request RECHECK.
 */
K6MB_FN int k6ss_rx_put(k6ss_bus_t *s,uint32_t now,uint16_t mode_id,
                        const uint8_t *payload,unsigned len,
                        const uint8_t callsign[8],const uint8_t *preview,
                        unsigned preview_len,uint32_t *generation,
                        int *notice_rc) {
  uint32_t seq;
  int r;
  if (!s || !generation || !notice_rc) return K6MB_E_MALFORMED;
  *notice_rc=K6SN_E_INVALID;
  r=k6mb_rx_put(&s->packets,mode_id,payload,len,generation);
  if (r!=K6MB_OK) return r;
  if (mode_id && preview && preview_len && preview_len<=K6SN_TEXT_MAX &&
      (k6ne_route(K6NE_F_RADIO,K6NE_NOTICE)&K6NE_TO_INBOX)) {
    *notice_rc=k6sn_publish(&s->notifications,now,mode_id,K6SN_INBOX,
                            K6SN_ACT_OPEN,0,callsign,preview,preview_len,
                            *generation,3600000u,&seq);
  }
  if (*notice_rc!=K6SN_OK && *notice_rc!=K6SN_DUPLICATE)
    s->rx_without_notice++;
  return K6MB_OK;
}
/* Host consults current packet activity, notifications and radio occupancy
 * to choose a *display state* and a *desired* LED animation. It never touches
 * an actual LED, LCD, antenna, or power switch. */
K6MB_FN unsigned k6ss_display(k6ss_bus_t *s,uint32_t now,uint32_t active) {
  if (!s) return K6SD_AWAKE;
  if (s->packets.tx.state==K6MB_STAGED || s->packets.tx.state==K6MB_CLAIMED ||
      s->packets.tnc_active) active|=K6SD_BUSY_PACKET;
  return k6sd_poll(&s->standby,now,active);
}
K6MB_FN unsigned k6ss_led(const k6ss_bus_t *s,unsigned tx,
                          unsigned battery_low,unsigned error) {
  return k6sn_led_policy(s?&s->notifications:0,tx,battery_low,error);
}
#endif
