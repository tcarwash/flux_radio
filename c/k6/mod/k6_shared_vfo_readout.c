/* Read-only resident notification status for the opt-in factory VFO badge.
 * This ABI is deliberately NOT part of the module callback table. Only
 * resident firmware can read it. It never grants action authority, marks
 * messages read, writes flash, or touches radio/GPIO/LED state.
 * SPDX-License-Identifier: MIT */
#include "k6_shared_services.h"
#include "k6_notification_engine.h"

extern k6ss_bus_t K6_SHARED_RESIDENT;

unsigned k6_shared_vfo_unread(void) {
    /* The one C-owned service contains the existing Rust/C packet mailbox
     * as its first member; no second queue or static allocation. */
    return k6ne_unread_vfo(&K6_SHARED_RESIDENT.notifications);
}

/* Copy the newest unread radio-inbox callsign (max 8 uppercase ASCII bytes)
 * into out for the shared top-bar status badge. Returns length, or 0 if none. */
unsigned k6_shared_vfo_last_callsign(uint8_t *out, unsigned cap) {
    const k6sn_box_t *b = &K6_SHARED_RESIDENT.notifications;
    unsigned i;
    if (!out || cap == 0 || b->count > K6SN_DEPTH) return 0;
    for (i = b->count; i > 0; i--) {
        const k6sn_notice_t *it = &b->queue[i - 1u];
        if (!it->unread || it->kind != K6SN_INBOX || !it->callsign[0]) continue;
        unsigned n = 0;
        while (n < 8u && n < cap && it->callsign[n]) {
            out[n] = it->callsign[n];
            n++;
        }
        return n;
    }
    return 0;
}
