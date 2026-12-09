/* Host-only display lab adapter. SPDX-License-Identifier: MIT */
#include "rf_rx.h"
#include "../../c/common/flux_scan_async.h"

typedef struct { flux_virtual_state_t *state; uint32_t hz; flux_rf_bandwidth_t bw; } preview_ctx_t;
static uint32_t preview_clock(void *p) {return (uint32_t)((preview_ctx_t*)p)->state->now_us;}
static int preview_restore(void *p) {
    preview_ctx_t *c=p;
    c->state->hz=c->hz;c->state->bandwidth=c->bw;c->state->tuned_us=c->state->now_us;
    return 0;
}

/* Output normalized intensity 0..255, one swept row in a synthetic scene.
 * Center is a demo-relative frequency, not an actual RF observation. */
int flux_virtual_preview_row(uint32_t frame, unsigned level, uint8_t *out, uint16_t count,
                             uint32_t settle, uint32_t dwell, uint32_t half,
                             unsigned scene)
{
    if (!out || count != 96 || level > 255 || settle > 20000 ||
        dwell < 100 || dwell > 20000 || half < 500 || half > 25000 || scene > 2) return 0;
    uint32_t cadence = dwell * count > 500000u ? dwell * count : 500000u;
    flux_virtual_state_t state = {
        .now_us = (uint64_t)frame * cadence, .narrow_half_hz = 2500,
        .wide_half_hz = half, .settle_us = settle, .floor_dbm = -125
    };
    flux_virtual_signal_t signals[] = {
        {100000000u + 5000u * (44u + (frame/4u)%9u), (int16_t)(-125 + (int)(level*100u/255u)), 0, 0, 0},
        {100085000u, (int16_t)(-125 + (int)(level*50u/255u)), 0, 0, 0},
        {100360000u, (int16_t)(-125 + (int)(level*70u/255u)), 2000000u, 700000u, 0}
    };
    if (scene == 1) { /* nearby continuous signals */
        signals[0].hz = 100240000u;
        signals[1].hz = 100255000u;
        signals[2].dbm = -125;
    } else if (scene == 2) { /* intermittent signal only */
        signals[0].dbm = signals[1].dbm = -125;
    }
    const flux_rf_t rf = {&state, signals, 3};
    flux_async_scan_t scan={0};
    flux_arbiter_t arb={0};
    if (flux_async_begin(&scan,&arb,100000000u,5000u,count,dwell,FLUX_RF_WIDE,1)!=FLUX_ASYNC_STARTED) return 0;
    preview_ctx_t ctx={&state,state.hz,state.bandwidth};
    /* Drive the state machine using an external virtual clock. A real event
     * loop would do unrelated work here while the receiver settles. */
    for (uint16_t i=0;i<count;++i) {
        int dbm;uint16_t index;
        if(flux_async_poll(&scan,&arb,&rf,preview_clock,preview_restore,&ctx,&dbm,&index)!=FLUX_ASYNC_TUNED) return 0;
        state.now_us+=dwell;
        if(flux_async_poll(&scan,&arb,&rf,preview_clock,preview_restore,&ctx,&dbm,&index)!=FLUX_ASYNC_SAMPLE || index!=i) return 0;
        out[i]=(uint8_t)((dbm+125)*255/100);
    }
    int dbm;uint16_t index;
    return flux_async_poll(&scan,&arb,&rf,preview_clock,preview_restore,&ctx,&dbm,&index)==FLUX_ASYNC_DONE;
}
