/* Flux K6 single notification policy: facility+severity -> output sinks.
 * Deliberately stateless: no second queue, owner, modem API, heap or SPI.
 * The existing K6SN notice queue remains the source of truth; severity and
 * facility of known trusted events are reconstructed from their reason tag.
 * Untrusted radio notices are always classified RADIO/NOTICE regardless
 * of the content of text, nonce or an attempted caller-supplied level.
 * SPDX-License-Identifier: MIT */
#ifndef K6_NOTIFICATION_ENGINE_H
#define K6_NOTIFICATION_ENGINE_H
#include "k6_shared_notifications.h"

#define K6NE_FN static __attribute__((unused))
#define K6NE_F_SYSTEM  1u
#define K6NE_F_RADIO   2u
#define K6NE_F_MODEM   3u
#define K6NE_F_POWER   4u
#define K6NE_F_STORAGE 5u
#define K6NE_F_SERIAL  6u

#define K6NE_DEBUG    0u
#define K6NE_INFO     1u
#define K6NE_NOTICE   2u
#define K6NE_WARNING  3u
#define K6NE_ERROR    4u
#define K6NE_CRITICAL 5u

#define K6NE_TO_SERIAL 1u
#define K6NE_TO_INBOX  2u
#define K6NE_TO_VFO    4u
#define K6NE_TO_LED    8u

#define K6NE_LED_OFF       0u
#define K6NE_LED_BREATHE   1u
#define K6NE_LED_DOUBLE    2u
#define K6NE_LED_URGENT    3u

/* Dispatch policy is deterministic and deliberately not user-controlled
 * yet. A facility may narrow an event, never grant a radio message SYSTEM
 * authority. Debug/status -> serial; info -> serial+Inbox (quiet);
 * notices -> Inbox, VFO, LED (radio also logs metadata only);
 * warnings/errors -> all four. */
K6NE_FN unsigned k6ne_route(unsigned facility,unsigned level) {
  if (facility<K6NE_F_SYSTEM || facility>K6NE_F_SERIAL ||
      level>K6NE_CRITICAL) return 0;
  if (level==K6NE_DEBUG) return K6NE_TO_SERIAL;
  if (level==K6NE_INFO) return K6NE_TO_SERIAL | K6NE_TO_INBOX;
  if (level==K6NE_NOTICE)
    return (facility==K6NE_F_RADIO ? K6NE_TO_SERIAL : 0u) |
           K6NE_TO_INBOX | K6NE_TO_VFO | K6NE_TO_LED;
  return K6NE_TO_SERIAL | K6NE_TO_INBOX | K6NE_TO_VFO | K6NE_TO_LED;
}

/* Existing trusted-host reason tags: SERIAL_BUSY=1, READY=2,
 * RX_FULL=3, MODEM_FAILED=4, INSTALL_FAILED=5, LOW_BATTERY=6,
 * MODULE_STOPPED=7, SPI_ERROR=8. Other reasons fail closed. */
K6NE_FN int k6ne_host_class(unsigned reason,unsigned *facility,
                            unsigned *level) {
  if (!facility || !level) return K6SN_E_INVALID;
  switch(reason) {
    case 1: *facility=K6NE_F_SERIAL;  *level=K6NE_WARNING; return 0;
    case 2: *facility=K6NE_F_SERIAL;  *level=K6NE_INFO; return 0;
    case 3: *facility=K6NE_F_MODEM;   *level=K6NE_WARNING; return 0;
    case 4: *facility=K6NE_F_MODEM;   *level=K6NE_ERROR; return 0;
    case 5: *facility=K6NE_F_STORAGE; *level=K6NE_ERROR; return 0;
    case 6: *facility=K6NE_F_POWER;   *level=K6NE_WARNING; return 0;
    case 7: *facility=K6NE_F_SYSTEM;  *level=K6NE_INFO; return 0;
    case 8: *facility=K6NE_F_STORAGE; *level=K6NE_ERROR; return 0;
    default:return K6SN_E_INVALID;
  }
}

/* Security boundary: source!=0 is never promoted to SYSTEM/ERROR even if
 * a forged nonce contains a trusted-host reason. All untrusted messages
 * get the same radio level and sink policy without interpreting text. */
K6NE_FN unsigned k6ne_notice_route(const k6sn_notice_t *n) {
  unsigned f,l;
  if (!n) return 0;
  if (n->source) {
    if (n->kind!=K6SN_INBOX && n->kind!=K6SN_MODEM) return 0;
    return k6ne_route(K6NE_F_RADIO,K6NE_NOTICE);
  }
  if (n->kind!=K6SN_SYSTEM && n->kind!=K6SN_ERROR) return 0;
  if (k6ne_host_class(n->nonce>>24,&f,&l)) return 0;
  return k6ne_route(f,l);
}

K6NE_FN unsigned k6ne_unread_vfo(const k6sn_box_t *b) {
  unsigned i,count=0;
  if (!b || b->count>K6SN_DEPTH) return 0;
  for (i=0;i<b->count;i++)
    if (b->queue[i].unread &&
        (k6ne_notice_route(&b->queue[i])&K6NE_TO_VFO)) count++;
  return count;
}

/* Return a chosen TIM17 PWM envelope; hardware ownership/manual light,
 * PTT, TX, sleep and module preemption remain in the existing Rust owner.
 * Existing informational unread notices may stay in Inbox without
 * lighting the VFO or LED. */
K6NE_FN unsigned k6ne_led_choice(const k6sn_box_t *b) {
  unsigned i,choice=K6NE_LED_OFF;
  if (!b || b->count>K6SN_DEPTH) return K6NE_LED_OFF;
  for (i=0;i<b->count;i++) {
    unsigned facility=0,level=0,next;
    const k6sn_notice_t *n=&b->queue[i];
    if (!n->unread || !(k6ne_notice_route(n)&K6NE_TO_LED)) continue;
    if (n->source) {facility=K6NE_F_RADIO;level=K6NE_NOTICE;}
    else if (k6ne_host_class(n->nonce>>24,&facility,&level)) continue;
    if (level>=K6NE_ERROR) next=K6NE_LED_URGENT;
    else if (level>=K6NE_WARNING) next=K6NE_LED_DOUBLE;
    else next=K6NE_LED_BREATHE;
    if (next>choice) choice=next;
  }
  return choice;
}
#endif
