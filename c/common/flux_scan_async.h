/* Nonblocking receive-only sweep; include the target rf_rx.h first.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_SCAN_ASYNC_H
#define FLUX_SCAN_ASYNC_H
#include "flux_scan.h"
#include "flux_lease.h"

enum {
    FLUX_ASYNC_ERROR=-1, FLUX_ASYNC_WAIT=0, FLUX_ASYNC_TUNED=1,
    FLUX_ASYNC_SAMPLE=2, FLUX_ASYNC_DONE=3, FLUX_ASYNC_BUSY=4, FLUX_ASYNC_STARTED=5
};
enum { FLUX_SCAN_IDLE, FLUX_SCAN_TUNE, FLUX_SCAN_SETTLE, FLUX_SCAN_RESTORE };
typedef struct {
    flux_scan_t scan;
    flux_lease_t lease;
    uint32_t ready_at;
    uint8_t phase, cancelled, shared_bus;
} flux_async_scan_t;

/* Begin takes exclusive receiver ownership for the entire sweep. The caller
 * must first arrange a board-specific restoration callback and snapshot under
 * that ownership (and BUS if necessary), before calling poll. Use the same
 * adapter, clock and restoration context throughout the sweep. Optional shared BUS ownership is taken
 * only around tune/sample/restore, never over settle. No RF changes on busy.
 * Zero-initialize state at first use; cannot begin over an active sweep. */
static inline int flux_async_begin(flux_async_scan_t *s,flux_arbiter_t *a,
    uint32_t first,uint32_t step,uint16_t count,uint32_t settle,
    flux_rf_bandwidth_t bandwidth,unsigned shared_bus) {
    if(!s || !a || s->phase!=FLUX_SCAN_IDLE || s->lease.id || shared_bus>1 ||
       settle>INT32_MAX) return FLUX_ASYNC_ERROR;
    flux_scan_t scan;
    if(!flux_scan_init(&scan,first,step,count,settle,bandwidth)) return FLUX_ASYNC_ERROR;
    if(!flux_lease_acquire(a,FLUX_RES_RF,&s->lease)) return FLUX_ASYNC_BUSY;
    s->scan=scan;s->phase=FLUX_SCAN_TUNE;s->cancelled=0;
    s->shared_bus=shared_bus;s->ready_at=0;
    return FLUX_ASYNC_STARTED;
}
static inline void flux_async_cancel(flux_async_scan_t *s) {
    if(s && s->phase!=FLUX_SCAN_IDLE) s->cancelled=1;
}
/* At most one tune, sample or restore per call, no delay function.
 * A failed restore retains RF ownership and can be retried. Poll again after
 * the last sample (or cancellation) to restore and release. Cancellation is
 * cooperative, never forcibly releases a still-configured receiver.
 * The clock is a wrapping monotonic uint32 microsecond clock; intervals
 * between polls must remain < half the range. The tune/read calls themselves
 * must be bounded; existing void RF adapter cannot report chip I/O faults.
 * Only SAMPLE modifies *dbm or *index. */
static inline int flux_async_poll(flux_async_scan_t *s,flux_arbiter_t *a,
    const flux_rf_t *rf,uint32_t (*clock)(void *),int (*restore)(void *),
    void *ctx,int *dbm,uint16_t *index) {
    if(!s || !a || !rf || !clock || !restore || !dbm || !index) return FLUX_ASYNC_ERROR;
    if(s->phase==FLUX_SCAN_IDLE) return FLUX_ASYNC_DONE;
    if(!flux_lease_valid(a,&s->lease)) return FLUX_ASYNC_ERROR;
    if(s->cancelled || s->scan.next==s->scan.count) s->phase=FLUX_SCAN_RESTORE;
    if(s->phase==FLUX_SCAN_SETTLE && (int32_t)(clock(ctx)-s->ready_at)<0)
        return FLUX_ASYNC_WAIT;
    flux_lease_t bus={0};
    if(s->shared_bus && !flux_lease_acquire(a,FLUX_RES_BUS,&bus)) return FLUX_ASYNC_BUSY;
    int rc=FLUX_ASYNC_ERROR;
    switch(s->phase) {
    case FLUX_SCAN_TUNE:
        flux_rf_tune_rx(rf,s->scan.first_hz+s->scan.step_hz*s->scan.next,s->scan.bandwidth);
        s->ready_at=clock(ctx)+s->scan.settle_us;
        s->phase=FLUX_SCAN_SETTLE;rc=FLUX_ASYNC_TUNED;break;
    case FLUX_SCAN_SETTLE:
        *dbm=flux_rf_rssi_dbm(rf);*index=s->scan.next++;
        s->phase=FLUX_SCAN_TUNE;rc=FLUX_ASYNC_SAMPLE;break;
    case FLUX_SCAN_RESTORE:
        if(restore(ctx)==0) {
            if(flux_lease_release(a,&s->lease)) {
                s->phase=FLUX_SCAN_IDLE;rc=FLUX_ASYNC_DONE;
            }
        }
        break;
    }
    if(bus.id && !flux_lease_release(a,&bus)) return FLUX_ASYNC_ERROR;
    return rc;
}
#endif
