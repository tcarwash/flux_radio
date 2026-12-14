/* Native radio UI only: bounded copy and local ACK/dismiss of the
 * single C-owned notification queue. No module/API27 callback is exported.
 * No serial disclosure, SPI access, GPIO, TX, heap or radio action.
 * SPDX-License-Identifier: MIT */
#include "k6_shared_services.h"
#include "k6_rx_inbox_bridge.h"
#include "../k6_widget_pane.h"
#include "k6_mem_groups.h"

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
  k6sn_box_t *b=&K6_SHARED_RESIDENT.notifications;
  unsigned i;
  /* Specialized, local-only ACK/DISMISS branch of k6sn_user_action.
   * Preserve the complete generic routine for other API consumers.
   * No OPEN/RECHECK or module-requested action can enter this entry point. */
  if(!sequence || (requested!=K6SN_ACT_ACK && requested!=K6SN_ACT_DISMISS) ||
     b->count>K6SN_DEPTH)return K6SN_E_INVALID;
  for(i=0;i<b->count;i++) {
    k6sn_notice_t *n=&b->queue[i];
    if(n->sequence!=sequence)continue;
    if(requested==K6SN_ACT_DISMISS)k6sn_erase(b,i);
    else if(n->unread) {n->unread=0;b->unread--;}
    return K6SN_OK;
  }
  return K6SN_E_NOT_FOUND;
}

/* Bridge a host-accepted provider RX frame into K6_SHARED_RESIDENT. */
int k6_inbox_bridge_rx(uint32_t now_ms, uint16_t mode_id,
                       const uint8_t *frame, unsigned len) {
  uint32_t gen = 0;
  int notice_rc = 0;
  return k6rx_bridge_packet(&K6_SHARED_RESIDENT, now_ms, mode_id,
                            frame, len, &gen, &notice_rc);
}

static uint8_t k6_widget_pane_state;

unsigned k6_widget_pane_mode(void) {
  return (unsigned)(k6_widget_pane_state % K6_PANE_MODE_COUNT);
}

unsigned k6_widget_pane_cycle(void) {
  k6_widget_pane_state = (uint8_t)((k6_widget_pane_state + 1u) % K6_PANE_MODE_COUNT);
  return (unsigned)k6_widget_pane_state;
}

int k6_widget_pane_format(unsigned rx_active, unsigned tx_active,
                          int peak_dbm, char *out, unsigned out_cap) {
  k6wp_state_t s;
  const k6sn_box_t *b = &K6_SHARED_RESIDENT.notifications;
  unsigned i;
  k6wp_init(&s);
  s.mode = (uint8_t)k6_widget_pane_mode();
  s.unread_count = b->unread;
  s.rx_active = (uint8_t)(rx_active ? 1u : 0u);
  s.tx_active = (uint8_t)(tx_active ? 1u : 0u);
  s.peak_dbm = (int16_t)peak_dbm;
  for (i = 0; i < b->count && i < K6SN_DEPTH; i++) {
    const k6sn_notice_t *n = &b->queue[i];
    if (n->unread && n->callsign[0]) {
      unsigned j;
      for (j = 0; j < 8u && n->callsign[j]; j++) s.sender[j] = (char)n->callsign[j];
      s.sender[j] = '\0';
      break;
    }
  }
  if (s.mode == K6_PANE_MODEM_STATUS) {
    const char *m = "READY";
    unsigned j;
    for (j = 0; m[j] && j + 1u < sizeof(s.mode_name); j++) s.mode_name[j] = m[j];
  }
  return k6wp_format_line(&s, out, out_cap);
}

int k6_mg_init_blob(const uint8_t *blob, unsigned len) {
  unsigned ng = 0;
  if (k6mg_validate_blob(blob, len, &ng, 0, 0) != 0) return -1;
  return (int)ng;
}

int k6_mg_group_name(const uint8_t *blob, unsigned len, unsigned group_id,
                     char *out, unsigned out_cap) {
  if (!out || out_cap < 4u) return -1;
  if (group_id == 0u) {
    out[0] = 'A'; out[1] = 'L'; out[2] = 'L'; out[3] = '\0';
    return 3;
  }
  return k6mg_group_name(blob, len, group_id, out, out_cap);
}

unsigned k6_mg_slot_matches(const uint8_t *blob, unsigned len, unsigned group_id,
                            uint16_t slot, const uint8_t *raw32) {
  uint32_t crc;
  if (group_id == 0u) return 1u;
  if (!raw32) return 0u;
  crc = k6mg_crc32(raw32, 32u);
  return k6mg_slot_group(blob, len, slot, crc) == group_id ? 1u : 0u;
}
