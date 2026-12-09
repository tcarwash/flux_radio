/* Cooperative background scan / foreground receiver handoff.
 * Include target rf_rx.h first. SPDX-License-Identifier: MIT */
#ifndef FLUX_RADIO_SESSION_H
#define FLUX_RADIO_SESSION_H
#include "flux_scan_async.h"

enum {
    FLUX_SESSION_ERROR=-1, FLUX_SESSION_IDLE=0, FLUX_SESSION_WAIT=1,
    FLUX_SESSION_SCAN_STARTED=2, FLUX_SESSION_TUNED=3,
    FLUX_SESSION_SAMPLE=4, FLUX_SESSION_RESTORED=5,
    FLUX_SESSION_FOREGROUND=6, FLUX_SESSION_BLOCKED=7
};
typedef struct {
    uint32_t first_hz, step_hz, settle_us;
    uint16_t count;
    flux_rf_bandwidth_t bandwidth;
    uint8_t shared_bus;
} flux_session_config_t;
typedef struct {
    flux_async_scan_t scan;
    flux_lease_t foreground;
    flux_session_config_t config;
    uint32_t epoch; /* new sweep: discard previous partial trace */
    uint8_t enabled, requested, configured;
} flux_radio_session_t;

/* Call only on a zero-initialized or fully stopped session. No hardware I/O.
 * A foreground owner is a logical RF client, not permission to transmit. */
static inline int flux_session_configure(flux_radio_session_t *s,
                                        const flux_session_config_t *c) {
    flux_scan_t check;
    if(!s || !c || s->enabled || s->requested || s->foreground.id ||
       s->scan.phase!=FLUX_SCAN_IDLE || c->shared_bus>1 ||
       c->settle_us>INT32_MAX ||
       !flux_scan_init(&check,c->first_hz,c->step_hz,c->count,c->settle_us,c->bandwidth))
        return 0;
    s->config=*c;s->configured=1;
    return 1;
}
static inline int flux_session_enable(flux_radio_session_t *s,unsigned enabled) {
    if(!s || !s->configured || enabled>1) return 0;
    s->enabled=enabled;
    if(!enabled) flux_async_cancel(&s->scan);
    return 1;
}
/* Request RF, optionally audio, without holding BUS across the foreground
 * session. Foreground clients acquire BUS separately for each transfer.
 * No new background tune/sample is allowed after a request. */
static inline int flux_session_request(flux_radio_session_t *s,uint8_t mask) {
    if(!s || !s->configured || s->foreground.id ||
       (mask!=FLUX_RES_RF && mask!=(FLUX_RES_RF|FLUX_RES_AUDIO))) return 0;
    if(s->requested && s->requested!=mask) return 0;
    s->requested=mask;
    flux_async_cancel(&s->scan);
    return 1;
}
/* Withdraw pending request (e.g. operator released PTT before grant).
 * Already requested cancellation still completes, then starts a fresh scan. */
static inline int flux_session_withdraw(flux_radio_session_t *s) {
    if(!s || s->foreground.id || !s->requested) return 0;
    s->requested=0;return 1;
}
/* Only release after the foreground client has stopped I/O and left hardware
 * in its desired idle/RX state. No TX or automatic radio reset here. */
static inline int flux_session_release(flux_radio_session_t *s,flux_arbiter_t *a) {
    if(!s || !flux_lease_release(a,&s->foreground)) return 0;
    s->requested=0;return 1;
}
/* snapshot is read-only, runs under RF and optional BUS lease, and may fail.
 * restore must restore that snapshot; failure retains ownership for retry.
 * Foreground grant is deliberately a separate poll after restoration.
 * Caller serializes operations, uses stable callbacks/context, and never
 * directly accesses hardware owned by another client. */
static inline int flux_session_poll(flux_radio_session_t *s,flux_arbiter_t *a,
    const flux_rf_t *rf,uint32_t (*clock)(void *),int (*snapshot)(void *),
    int (*restore)(void *),void *ctx,int *dbm,uint16_t *index) {
    if(!s || !a || !rf || !clock || !snapshot || !restore || !dbm || !index ||
       !s->configured) return FLUX_SESSION_ERROR;
    if(s->foreground.id)
        return flux_lease_valid(a,&s->foreground)?FLUX_SESSION_FOREGROUND:FLUX_SESSION_ERROR;
    if(s->scan.phase!=FLUX_SCAN_IDLE) {
        if(s->requested || !s->enabled) flux_async_cancel(&s->scan);
        int rc=flux_async_poll(&s->scan,a,rf,clock,restore,ctx,dbm,index);
        switch(rc) {
        case FLUX_ASYNC_TUNED:return FLUX_SESSION_TUNED;
        case FLUX_ASYNC_SAMPLE:return FLUX_SESSION_SAMPLE;
        case FLUX_ASYNC_DONE:return FLUX_SESSION_RESTORED;
        case FLUX_ASYNC_WAIT:return FLUX_SESSION_WAIT;
        case FLUX_ASYNC_BUSY:return FLUX_SESSION_BLOCKED;
        default:return FLUX_SESSION_ERROR;
        }
    }
    if(s->requested)
        return flux_lease_acquire(a,s->requested,&s->foreground)?
            FLUX_SESSION_FOREGROUND:FLUX_SESSION_BLOCKED;
    if(!s->enabled) return FLUX_SESSION_IDLE;
    /* Do not reuse generation labels on exhaustion. */
    if(s->epoch==UINT32_MAX) return FLUX_SESSION_ERROR;
    const flux_session_config_t *c=&s->config;
    flux_lease_t bus={0};
    if(c->shared_bus && !flux_lease_acquire(a,FLUX_RES_BUS,&bus))
        return FLUX_SESSION_BLOCKED;
    int rc=flux_async_begin(&s->scan,a,c->first_hz,c->step_hz,c->count,
                             c->settle_us,c->bandwidth,c->shared_bus);
    if(rc==FLUX_ASYNC_STARTED) {
        if(snapshot(ctx)!=0) {
            /* Snapshot is read-only, no tuning has taken place. */
            if(!flux_lease_release(a,&s->scan.lease)) rc=FLUX_ASYNC_ERROR;
            else {s->scan.phase=FLUX_SCAN_IDLE;rc=FLUX_ASYNC_ERROR;}
        } else ++s->epoch;
    }
    if(bus.id && !flux_lease_release(a,&bus)) return FLUX_SESSION_ERROR;
    return rc==FLUX_ASYNC_STARTED?FLUX_SESSION_SCAN_STARTED:
           rc==FLUX_ASYNC_BUSY?FLUX_SESSION_BLOCKED:FLUX_SESSION_ERROR;
}
#endif
