/* Native radio UI only: bounded copy and local ACK/dismiss of the
 * single C-owned notification queue. No module/API27 callback is exported.
 * No serial disclosure, SPI access, GPIO, TX, heap or radio action.
 * SPDX-License-Identifier: MIT */
#include "k6_shared_services.h"

extern k6ss_bus_t K6_SHARED_RESIDENT;
_Static_assert(sizeof(k6sn_notice_t) == 56, "shared notice ABI changed");

/* Low byte: count, high byte: unread. -1 for corrupt bookkeeping. */
int k6_inbox_status(void) {
  const k6sn_box_t *b=&K6_SHARED_RESIDENT.notifications;
  if(b->count>K6SN_DEPTH || b->unread>b->count)return -1;
  return (int)b->count | ((int)b->unread<<8);
}
/* All strings are checked before exposing them to the native Rust drawer.
 * The destination is a native-local copy, never a pointer into the queue. */
int k6_inbox_copy(unsigned index,k6sn_notice_t *out) {
  unsigned i;
  if(!out || k6_inbox_status()<0 ||
     k6sn_get(&K6_SHARED_RESIDENT.notifications,index,out)!=K6SN_OK)
    return -1;
  if(out->length==0 || out->length>K6SN_TEXT_MAX ||
     out->kind<K6SN_SYSTEM || out->kind>K6SN_INBOX ||
     out->action<K6SN_ACT_ACK || out->action>K6SN_ACT_DISMISS)
    return -1;
  for(i=0;i<out->length;i++)
    if(out->text[i]<32 || out->text[i]>126)return -1;
  if(out->kind==K6SN_INBOX && out->callsign[0] &&
     !k6sn_call_valid(out->callsign))
    return -1;
  return 0;
}
/* Only an actual local Menu / # event in the native Inbox mode invokes
 * this. No module callback, packet payload or serial command can request it.
 * All server-side sequence/gesture checks remain in k6sn_user_action(). */
int k6_inbox_local_action(uint32_t sequence,unsigned requested) {
  uint8_t intent=0;
  if(!sequence || (requested!=K6SN_ACT_ACK &&
                   requested!=K6SN_ACT_DISMISS))return -1;
  return k6sn_user_action(&K6_SHARED_RESIDENT.notifications,
                          sequence,(uint8_t)requested,1,&intent);
}
