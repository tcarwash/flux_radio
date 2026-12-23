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
static uint32_t k6_inbox_freq_seq[K6SN_DEPTH];
static uint32_t k6_inbox_freq_hz[K6SN_DEPTH];

static const k6sn_notice_t *k6_latest_radio_notice(void);

void k6_inbox_record_rx_freq(uint32_t hz) {
  const k6sn_notice_t *best = k6_latest_radio_notice();
  if (hz < 100000000u || hz > 520000000u) return;
  if (best && best->sequence) {
    unsigned slot = (unsigned)(best->sequence % K6SN_DEPTH);
    k6_inbox_freq_seq[slot] = best->sequence;
    k6_inbox_freq_hz[slot] = hz;
  }
}

uint32_t k6_inbox_notice_freq(unsigned index) {
  const k6sn_box_t *b = &K6_SHARED_RESIDENT.notifications;
  const k6sn_notice_t *n;
  unsigned slot;
  if (b->count > K6SN_DEPTH || index >= b->count) return 0u;
  n = &b->queue[index];
  if (n->kind != K6SN_MODEM && n->kind != K6SN_INBOX) return 0u;
  slot = (unsigned)(n->sequence % K6SN_DEPTH);
  return (n->sequence && k6_inbox_freq_seq[slot] == n->sequence) ? k6_inbox_freq_hz[slot] : 0u;
}

const char *k6_mode_label(uint16_t mode_id) {
  switch (mode_id) {
    case 1u: return "APRS-1200";
    case 0x0100u: return "SOTTO TEST";
    case 0x0101u: return "SOTTO RF";
    case 0x0102u: return "SOTTO";
    case 0x0200u: return "LOOPBACK";
    case 0x0201u: return "FSK-1200";
    case 0x0202u: return "PIGFSK";
    case 0x0203u: return "MFSK-16";
    case 0x0204u: return "ARCADE";
    default: return 0;
  }
}

static const k6sn_notice_t *k6_latest_radio_notice(void) {
  const k6sn_box_t *b = &K6_SHARED_RESIDENT.notifications;
  const k6sn_notice_t *best = 0;
  unsigned i;
  if (b->count > K6SN_DEPTH) return 0;
  for (i = 0; i < b->count; i++) {
    const k6sn_notice_t *n = &b->queue[i];
    if (n->kind != K6SN_MODEM && n->kind != K6SN_INBOX) continue;
    if (!best || (n->unread && !best->unread) ||
        (n->unread == best->unread && n->sequence > best->sequence))
      best = n;
  }
  return best;
}

/* Reuse k6_latest_radio_notice() so the top-bar badge and Widget Pane always
 * agree on the newest unread radio callsign without duplicating the scan loop. */
static unsigned k6_copy_call(const k6sn_notice_t *n, uint8_t *out, unsigned cap) {
  unsigned j = 0;
  if (!out || !cap || !n || !n->callsign[0]) return 0;
  while (j < 8u && j < cap && n->callsign[j]) {
    out[j] = n->callsign[j];
    j++;
  }
  return j;
}

unsigned k6_shared_vfo_last_callsign(uint8_t *out, unsigned cap) {
  const k6sn_notice_t *n = k6_latest_radio_notice();
  if (!n || !n->unread || n->kind != K6SN_INBOX) return 0;
  return k6_copy_call(n, out, cap);
}

unsigned k6_widget_pane_mode(void) {
  return (unsigned)(k6_widget_pane_state % K6_PANE_MODE_COUNT);
}

unsigned k6_widget_pane_cycle(void) {
  k6_widget_pane_state = (uint8_t)((k6_widget_pane_state + 1u) % K6_PANE_MODE_COUNT);
  return (unsigned)k6_widget_pane_state;
}

int k6_widget_pane_format(unsigned rx_active, unsigned tx_active,
                          int peak_dbm, char *out, unsigned out_cap) {
  const k6sn_box_t *b = &K6_SHARED_RESIDENT.notifications;
  const k6sn_notice_t *latest = k6_latest_radio_notice();
  unsigned mode = k6_widget_pane_mode(), pos = 0;
  if (!out || out_cap < 2u) return -1;
  out[0] = '\0';
  if (mode == K6_PANE_VFO_B) return 0;
  if (mode == K6_PANE_INBOX_TICKER) {
    pos = k6wp_append_str(out, pos, out_cap, "INBOX ");
    pos = k6wp_append_int(out, pos, out_cap, (int)b->unread);
    pos = k6wp_append_str(out, pos, out_cap, " NEW");
    if (latest && latest->unread && latest->callsign[0]) {
      pos = k6wp_append_str(out, pos, out_cap, " ");
      pos += k6_copy_call(latest, (uint8_t *)out + pos, out_cap - pos - 1u);
      out[pos] = '\0';
    }
    return (int)pos;
  }
  if (mode == K6_PANE_MINI_WF) {
    pos = k6wp_append_str(out, pos, out_cap, "WF PEAK ");
    pos = k6wp_append_int(out, pos, out_cap, peak_dbm);
    return (int)k6wp_append_str(out, pos, out_cap, " dBm");
  }
  {
    const char *m = latest ? k6_mode_label(latest->source) : 0;
    pos = k6wp_append_str(out, pos, out_cap, "MODEM ");
    pos = k6wp_append_str(out, pos, out_cap, m ? m : "READY");
    if (tx_active) pos = k6wp_append_str(out, pos, out_cap, " TX");
    else if (rx_active) pos = k6wp_append_str(out, pos, out_cap, " RX");
    return (int)pos;
  }
}

int k6_widget_pane_preview(char *out, unsigned out_cap) {
  const k6sn_notice_t *n = k6_latest_radio_notice();
  unsigned pos = 0, i;
  if (!n || !out || out_cap < 2u) return 0;
  if (n->length == 0 || n->length > K6SN_TEXT_MAX) return 0;
  if (n->kind == K6SN_INBOX && n->callsign[0]) {
    pos += k6_copy_call(n, (uint8_t *)out + pos, out_cap - pos - 1u);
    if (pos + 2u < out_cap) { out[pos++] = ':'; out[pos++] = ' '; }
  }
  for (i = 0; i < n->length && pos + 1u < out_cap; i++) {
    uint8_t c = n->text[i];
    if (c < 32u || c > 126u) return 0;
    out[pos++] = (char)c;
  }
  out[pos] = '\0';
  return (int)pos;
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
