/* Explicit opt-in *diagnostic* publisher for the native K6 Inbox.
 * No radio modem/RF, no SPI, no host trusted-system impersonation.
 * Only four predetermined, boot-local messages are accepted over serial.
 * Never compile into a normal or non-Inbox image. SPDX-License-Identifier: MIT */
#include "k6_shared_services.h"

extern k6ss_bus_t K6_SHARED_RESIDENT;

int k6_inbox_test_publish(unsigned which) {
    uint32_t seq;
    uint8_t msg[] = "SERIAL TEST 1";
    if (which < 1u || which > 4u)
        return K6SN_E_INVALID;
    msg[12] = (uint8_t)('0' + which);
    /* Nonzero source, untrusted/non-system kind, fixed text, fixed nonce.
     * Repeating an index is deduplicated, including after local ACK. */
    return k6sn_publish(&K6_SHARED_RESIDENT.notifications,
        0u, 4242u + which, K6SN_INBOX, K6SN_ACT_OPEN, 0u,
        0, msg, 13u, which, 0u, &seq);
}
