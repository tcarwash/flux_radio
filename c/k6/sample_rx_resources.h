/* Receive backend resource transaction. Platform owns the real hardware.
 * Never assumes availability, never keys TX. SPDX-License-Identifier: MIT */
#ifndef FLUX_SAMPLE_RX_RESOURCES_H
#define FLUX_SAMPLE_RX_RESOURCES_H
#include <stdint.h>
enum { SRX_TIMER=0, SRX_CLOCK=1, SRX_ROUTE=2, SRX_VECTOR=3, SRX_DMA=4, SRX_COUNT=5 };
enum { SRX_OK=0, SRX_BUSY=-1, SRX_IO=-2, SRX_QUARANTINED=-3, SRX_INVALID=-4 };
typedef struct {
    /* A failed claim must leave that individual resource unmodified.
       QUARANTINED means claim may have changed it; release is mandatory. */
    int (*claim)(void *ctx,unsigned resource);
    /* Release must be idempotent and verify quiescence. On failure all
       dependencies below the failed resource remain held. */
    int (*release)(void *ctx,unsigned resource);
} srx_ops;
typedef struct {
    uint8_t held, fault;
} srx_lease;
int srx_open(srx_lease *s,const srx_ops *ops,void *ctx);
int srx_close(srx_lease *s,const srx_ops *ops,void *ctx);
#endif
