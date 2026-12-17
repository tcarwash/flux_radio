/* Receive acquisition lifecycle; internal experimental API. SPDX-License-Identifier: MIT */
#ifndef FLUX_SAMPLE_CAPTURE_H
#define FLUX_SAMPLE_CAPTURE_H
#include "sample_service.h"
enum { FSC_IDLE=0, FSC_RUNNING=1, FSC_FAULT=2 };
enum { FSC_IO=-6, FSC_DENIED=-7, FSC_QUARANTINED=-8 };
/* Backend callbacks are foreground-only. open must rollback on failure, or return FSC_QUARANTINED
 * if cleanup cannot be verified (owner and storage then remain leased);
 * close must synchronously quiesce acquisition before returning OK.
 * poll returns EMPTY, OK (one complete block), or a negative fatal error.
 * No interrupt may write into the service queue. */
typedef struct {
    int (*open)(void *ctx,const fss_config *cfg);
    int (*poll)(void *ctx,uint32_t *first,int16_t *out,uint16_t frames);
    int (*close)(void *ctx);
} fsc_ops;
typedef struct {
    fss_service queue;
    const fsc_ops *ops;
    void *ctx;
    int last_error;
    uint8_t state;
} fsc_capture;
/* On FSC_QUARANTINED the caller must retain storage and use trusted revoke.
 * The returned lease is valid for cleanup only. */
int fsc_open(fsc_capture *c,const fsc_ops *ops,void *ctx,uint32_t owner,
             const fss_config *cfg,int16_t *storage,size_t words,
             uint8_t slots,uint32_t *lease);
int fsc_pump(fsc_capture *c,uint32_t lease,int16_t *scratch,size_t words);
int fsc_close(fsc_capture *c,uint32_t lease);
/* Trusted host cleanup for module exit/PTT/retune/shutdown. */
int fsc_revoke(fsc_capture *c,uint32_t owner);
#endif
