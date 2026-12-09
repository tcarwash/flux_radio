/* Flux K6 typed, bounded radio-wide notification queue — host-side prototype.
 * No module API, RF transmit, SPI write, heap, GPIO or static mutable state.
 * A future host service may own this beside the established API27 packet bus;
 * no firmware ABI or resident RAM allocation is made by including this file.
 * SPDX-License-Identifier: MIT */
#ifndef K6_SHARED_NOTIFICATIONS_H
#define K6_SHARED_NOTIFICATIONS_H
#include <stdint.h>
#define K6SN_FN static __attribute__((unused))
#define K6SN_VERSION 1u
#define K6SN_DEPTH 4u
#define K6SN_TEXT_MAX 24u
#define K6SN_TTL_MAX_MS 86400000u
#define K6SN_SYSTEM 1u
#define K6SN_ERROR 2u
#define K6SN_MODEM 3u
#define K6SN_INBOX 4u
#define K6SN_ACT_ACK 1u
#define K6SN_ACT_OPEN 2u
#define K6SN_ACT_RECHECK 3u
#define K6SN_ACT_DISMISS 4u
#define K6SN_LED_BREATHE 0u
#define K6SN_LED_UNREAD 1u
#define K6SN_LED_ERROR 2u
#define K6SN_LED_BATTERY 3u
#define K6SN_LED_TX 4u
#define K6SN_OK 0
#define K6SN_DUPLICATE 1
#define K6SN_E_INVALID (-1)
#define K6SN_E_FULL (-2)
#define K6SN_E_NOT_FOUND (-3)
#define K6SN_E_GESTURE (-4)
#define K6SN_E_REFUSED (-5)

/* Caller owned: the publication data is copied and never retained by pointer.
 * Source=0 is reserved for trusted resident system notices; modules must have
 * a nonzero ID. Identifiers and arbitrary ASCII text cannot request actions.
 * A source/nonce pair identifies repeats from one producer. */
typedef struct {
  uint32_t sequence;
  uint32_t created_ms;
  uint32_t ttl_ms;
  uint32_t nonce;
  uint16_t source;
  uint8_t kind;
  uint8_t action;                /* host-approved allowlisted action */
  uint8_t unread;
  uint8_t length;
  uint8_t callsign[8];          /* canonical zero-padded uppercase station */
  uint8_t text[K6SN_TEXT_MAX]; /* printable ASCII; never a command */
} k6sn_notice_t;

typedef struct {
  uint32_t generation;
  uint32_t rejected_full;
  uint32_t expired;
  uint8_t count;
  uint8_t unread;
  k6sn_notice_t queue[K6SN_DEPTH]; /* oldest first; compact on dismissal */
} k6sn_box_t;

K6SN_FN void k6sn_init(k6sn_box_t *b) {
  unsigned i;
  uint8_t *p=(uint8_t*)b;
  if (!b) return;
  for (i=0;i<sizeof(*b);i++) p[i]=0;
}
K6SN_FN void k6sn_zero(k6sn_notice_t *n) {
  unsigned i;
  uint8_t *p=(uint8_t*)n;
  for (i=0;i<sizeof(*n);i++) p[i]=0;
}
K6SN_FN int k6sn_call_valid(const uint8_t *c) {
  unsigned i, letters=0, digits=0, nonzero=0, zero=0;
  if (!c) return 0;
  for (i=0;i<8;i++) {
    if (!c[i]) {zero=1;continue;}
    if (zero) return 0;
    if (c[i]>='A'&&c[i]<='Z') letters++;
    else if (c[i]>='0'&&c[i]<='9') digits++;
    else return 0;
    nonzero++;
  }
  return nonzero>=3 && letters && digits;
}
K6SN_FN void k6sn_erase(k6sn_box_t *b, unsigned index) {
  unsigned i;
  if (!b || b->count>K6SN_DEPTH || index>=b->count) return;
  if (b->queue[index].unread) b->unread--;
  for (i=index;i+1<b->count;i++) {
    unsigned j;
    uint8_t *dst=(uint8_t*)&b->queue[i];
    const uint8_t *src=(const uint8_t*)&b->queue[i+1];
    for(j=0;j<sizeof(k6sn_notice_t);j++) dst[j]=src[j];
  }
  b->count--;
  k6sn_zero(&b->queue[b->count]);
}
/* Expire exactly elapsed >= ttl, wrap-safe for TTL at most 24 hours.
 * No automatic SPI save, RF response or user alert when a notice expires. */
K6SN_FN void k6sn_expire(k6sn_box_t *b, uint32_t now_ms) {
  unsigned i=0;
  if (!b || b->count>K6SN_DEPTH) return;
  while (i<b->count) {
    k6sn_notice_t *n=&b->queue[i];
    if (n->ttl_ms && (uint32_t)(now_ms-n->created_ms)<0x80000000u &&
        (uint32_t)(now_ms-n->created_ms)>=n->ttl_ms) {
      k6sn_erase(b,i);
      b->expired++;
    } else i++;
  }
}
K6SN_FN uint32_t k6sn_next(k6sn_box_t *b) {
  if (++b->generation==0) b->generation=1;
  return b->generation;
}
/* trusted_host=1 is reserved for trusted resident calls, never supplied by
 * a modem or OTA packet. Error/system/recheck events cannot be forged by
 * module messages. Incoming messages may only ACK/OPEN/DISMISS on user input.
 * A quota of two unread messages per module and one reserved system slot
 * prevents arbitrary packet bursts from starving radio safety notifications.
 * A full queue may replace only the oldest already-ACKed entry, never unread.
 */
K6SN_FN int k6sn_publish(k6sn_box_t *b, uint32_t now_ms, uint16_t source,
                         uint8_t kind, uint8_t action, uint8_t trusted_host,
                         const uint8_t *callsign, const uint8_t *text,
                         unsigned n, uint32_t nonce, uint32_t ttl_ms,
                         uint32_t *seq_out) {
  unsigned i, own=0, modules=0, old_ack=K6SN_DEPTH;
  k6sn_notice_t *out;
  if (!b || b->count>K6SN_DEPTH || !text || !seq_out || !n || n>K6SN_TEXT_MAX || !nonce ||
      trusted_host>1 || ttl_ms>K6SN_TTL_MAX_MS ||
      (kind!=K6SN_SYSTEM&&kind!=K6SN_ERROR&&kind!=K6SN_MODEM&&kind!=K6SN_INBOX) ||
      (action!=K6SN_ACT_ACK&&action!=K6SN_ACT_OPEN&&
       action!=K6SN_ACT_RECHECK&&action!=K6SN_ACT_DISMISS)) return K6SN_E_INVALID;
  if ((!trusted_host && (!source || kind==K6SN_SYSTEM || kind==K6SN_ERROR ||
                         action==K6SN_ACT_RECHECK)) ||
      (trusted_host && source) ||
      (trusted_host && kind!=K6SN_SYSTEM && kind!=K6SN_ERROR) ||
      (!trusted_host && kind!=K6SN_MODEM && kind!=K6SN_INBOX)) return K6SN_E_REFUSED;
  if (callsign && !k6sn_call_valid(callsign)) return K6SN_E_INVALID;
  for (i=0;i<n;i++) if (text[i]<32 || text[i]>126) return K6SN_E_INVALID;
  k6sn_expire(b,now_ms);
  for (i=0;i<b->count;i++) {
    k6sn_notice_t *it=&b->queue[i];
    if (it->source==source && it->kind==kind && it->nonce==nonce) {
      *seq_out=it->sequence;
      return K6SN_DUPLICATE; /* never mark an ACKed item unread again */
    }
    if (it->source!=0) modules++;
    if (it->source==source && it->source!=0 && it->unread) own++;
    /* Module producers never evict reserved host/system notices. */
    if (old_ack==K6SN_DEPTH && !it->unread && (trusted_host || it->source))
      old_ack=i;
  }
  if ((!trusted_host && own>=2) ||
      ((b->count==K6SN_DEPTH || (!trusted_host && modules>=K6SN_DEPTH-1)) &&
       old_ack==K6SN_DEPTH)) {
    b->rejected_full++;
    return K6SN_E_FULL;
  }
  if (b->count==K6SN_DEPTH || (!trusted_host && modules>=K6SN_DEPTH-1))
    k6sn_erase(b,old_ack);
  out=&b->queue[b->count++];
  k6sn_zero(out);
  out->sequence=k6sn_next(b);
  out->created_ms=now_ms;
  out->ttl_ms=ttl_ms;
  out->nonce=nonce;
  out->source=source;
  out->kind=kind;
  out->action=action;
  out->unread=1;
  out->length=(uint8_t)n;
  if (callsign) for (i=0;i<8;i++) out->callsign[i]=callsign[i];
  for (i=0;i<n;i++) out->text[i]=text[i];
  b->unread++;
  *seq_out=out->sequence;
  return K6SN_OK;
}
/* Snapshot by value; no returned pointer into a host-owned/volatile queue. */
K6SN_FN int k6sn_get(const k6sn_box_t *b, unsigned index, k6sn_notice_t *out) {
  if (!b || !out) return K6SN_E_INVALID;
  if (b->count>K6SN_DEPTH || index>=b->count) return K6SN_E_NOT_FOUND;
  {
    unsigned i;
    uint8_t *dst=(uint8_t*)out;
    const uint8_t *src=(const uint8_t*)&b->queue[index];
    for(i=0;i<sizeof(k6sn_notice_t);i++) dst[i]=src[i];
  }
  return K6SN_OK;
}
/* Explicit local gesture and exact sequence required. Return an *intent*,
 * not permission to execute it. The host must perform separate authorization
 * for RECHECK, and no handler may ever interpret text as a command.
 */
K6SN_FN int k6sn_user_action(k6sn_box_t *b, uint32_t sequence,
                            uint8_t requested, uint8_t local_gesture,
                            uint8_t *intent_out) {
  unsigned i;
  if (!b || b->count>K6SN_DEPTH || !intent_out || !sequence || requested<K6SN_ACT_ACK ||
      requested>K6SN_ACT_DISMISS) return K6SN_E_INVALID;
  if (local_gesture!=1) return K6SN_E_GESTURE;
  for (i=0;i<b->count;i++) {
    k6sn_notice_t *n=&b->queue[i];
    if (n->sequence!=sequence) continue;
    if (requested!=K6SN_ACT_ACK && requested!=K6SN_ACT_DISMISS &&
        requested!=n->action) return K6SN_E_REFUSED;
    if (requested==K6SN_ACT_RECHECK && n->source!=0) return K6SN_E_REFUSED;
    *intent_out=requested;
    if (requested==K6SN_ACT_DISMISS) k6sn_erase(b,i);
    else if (n->unread) {n->unread=0;b->unread--;}
    return K6SN_OK;
  }
  return K6SN_E_NOT_FOUND;
}
/* One LED owner in the future firmware; this routine only chooses a pattern.
 * Critical existing TX LED must never be masked by incoming notifications. */
K6SN_FN unsigned k6sn_led_policy(const k6sn_box_t *b, unsigned tx,
                                 unsigned battery_low, unsigned error_latched) {
  unsigned i;
  if (tx) return K6SN_LED_TX;
  if (battery_low) return K6SN_LED_BATTERY;
  if (error_latched) return K6SN_LED_ERROR;
  if (b && b->count>K6SN_DEPTH) return K6SN_LED_ERROR;
  if (b) for (i=0;i<b->count;i++)
    if (b->queue[i].unread && b->queue[i].kind==K6SN_ERROR) return K6SN_LED_ERROR;
  if (b && b->unread) return K6SN_LED_UNREAD;
  return K6SN_LED_BREATHE;
}
#endif
