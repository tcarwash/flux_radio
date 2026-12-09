/* SPDX-License-Identifier: MIT */
#include <assert.h>
#include "../../radios/virtual/rf_rx.h"
#include "../../c/common/flux_scan_async.h"

typedef struct {
    flux_virtual_state_t state;
    unsigned restored,fail;
    uint32_t saved_hz;
    flux_rf_bandwidth_t saved_bw;
} ctx_t;
static uint32_t clock_us(void *p) {return (uint32_t)((ctx_t*)p)->state.now_us;}
static int restore(void *p) {
    ctx_t *c=p;
    ++c->restored;
    if(c->fail) return -1;
    c->state.hz=c->saved_hz;c->state.bandwidth=c->saved_bw;
    c->state.tuned_us=c->state.now_us;
    return 0;
}
static void leases(void) {
    flux_arbiter_t a={0};
    flux_lease_t rf={0},bus={0},both={0};
    assert(flux_lease_acquire(&a,FLUX_RES_RF,&rf));
    assert(!flux_lease_acquire(&a,FLUX_RES_RF|FLUX_RES_BUS,&both));
    assert(!both.id && !a.held[3]);
    assert(flux_lease_acquire(&a,FLUX_RES_BUS|FLUX_RES_DISPLAY,&bus));
    flux_lease_t partial=bus;partial.mask=FLUX_RES_BUS;
    assert(!flux_lease_release(&a,&partial));
    flux_lease_t stale=bus;
    assert(flux_lease_release(&a,&bus));
    assert(flux_lease_acquire(&a,FLUX_RES_BUS,&bus));
    assert(!flux_lease_release(&a,&stale));
    assert(flux_lease_valid(&a,&bus));
    assert(!flux_lease_acquire(&a,FLUX_RES_AUDIO,&bus));
    assert(flux_lease_release(&a,&bus) && flux_lease_release(&a,&rf));
    a.generation=UINT32_MAX;
    assert(!flux_lease_acquire(&a,FLUX_RES_AUDIO,&both));
}
static void scan(void) {
    ctx_t c={.state={.now_us=UINT32_MAX-50,.hz=146520000,
        .narrow_half_hz=2500,.wide_half_hz=5000,.settle_us=100,.floor_dbm=-125},
        .saved_hz=146520000,.saved_bw=FLUX_RF_NARROW};
    const flux_virtual_signal_t sig={100000000,-40,0,0,0};
    const flux_rf_t rf={&c.state,&sig,1};
    flux_arbiter_t a={0};
    flux_async_scan_t s={0},other={0};
    flux_lease_t bus={0},audio={0};
    uint16_t index=999;int dbm=999;
#define POLL() flux_async_poll(&s,&a,&rf,clock_us,restore,&c,&dbm,&index)
    assert(flux_async_begin(&s,0,100000000,10000,2,100,FLUX_RF_WIDE,1)==FLUX_ASYNC_ERROR);
    assert(flux_async_begin(&s,&a,100000000,10000,2,UINT32_MAX,FLUX_RF_WIDE,1)==FLUX_ASYNC_ERROR);
    assert(!a.held[0]);
    assert(flux_async_begin(&s,&a,100000000,10000,2,100,FLUX_RF_WIDE,1)==FLUX_ASYNC_STARTED);
    assert(flux_async_begin(&other,&a,100000000,10000,2,100,FLUX_RF_WIDE,1)==FLUX_ASYNC_BUSY);
    assert(flux_lease_acquire(&a,FLUX_RES_BUS,&bus));
    assert(POLL()==FLUX_ASYNC_BUSY && c.state.hz==c.saved_hz);
    assert(flux_lease_release(&a,&bus));
    assert(POLL()==FLUX_ASYNC_TUNED && c.state.hz==100000000);
    assert(c.state.now_us==UINT32_MAX-50u && !a.held[3]);
    assert(flux_lease_acquire(&a,FLUX_RES_AUDIO|FLUX_RES_BUS,&audio));
    c.state.now_us+=99;
    assert(POLL()==FLUX_ASYNC_WAIT && dbm==999 && index==999);
    ++c.state.now_us;
    assert(POLL()==FLUX_ASYNC_BUSY);
    assert(flux_lease_release(&a,&audio));
    assert(POLL()==FLUX_ASYNC_SAMPLE && index==0 && dbm==-40);
    assert(POLL()==FLUX_ASYNC_TUNED && c.state.hz==100010000);
    c.state.now_us+=100;
    assert(POLL()==FLUX_ASYNC_SAMPLE && index==1 && dbm==-125);
    c.fail=1;
    assert(POLL()==FLUX_ASYNC_ERROR && a.held[0] && !a.held[3]);
    assert(flux_async_begin(&other,&a,100000000,10000,2,100,FLUX_RF_WIDE,1)==FLUX_ASYNC_BUSY);
    c.fail=0;
    assert(POLL()==FLUX_ASYNC_DONE && c.state.hz==c.saved_hz && c.restored==2 && !a.held[0]);
    assert(POLL()==FLUX_ASYNC_DONE && c.restored==2);
    assert(flux_async_begin(&s,&a,100000000,10000,2,100,FLUX_RF_WIDE,1)==FLUX_ASYNC_STARTED);
    assert(POLL()==FLUX_ASYNC_TUNED);
    flux_async_cancel(&s);
    assert(flux_lease_acquire(&a,FLUX_RES_BUS,&bus));
    assert(POLL()==FLUX_ASYNC_BUSY && a.held[0]);
    assert(flux_lease_release(&a,&bus));
    assert(POLL()==FLUX_ASYNC_DONE && !a.held[0] && c.state.hz==c.saved_hz);
    assert(index==1 && dbm==-125);
}
int main(void) {leases();scan();return 0;}
