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
