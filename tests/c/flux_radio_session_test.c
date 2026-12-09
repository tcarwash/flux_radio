/* SPDX-License-Identifier: MIT */
#include <assert.h>
#include "../../radios/virtual/rf_rx.h"
#include "../../c/common/flux_radio_session.h"
typedef struct {
    flux_virtual_state_t state;
    flux_arbiter_t *arb;
    uint32_t saved;
    flux_rf_bandwidth_t bw;
    int snapshots,restores,fail_save,fail_restore;
} ctx_t;
static uint32_t clock_us(void *p){return (uint32_t)((ctx_t*)p)->state.now_us;}
static int snapshot(void *p){
    ctx_t *c=p;
    assert(c->arb->held[0] && c->arb->held[3]);
    ++c->snapshots;
    if(c->fail_save)return -1;
    c->saved=c->state.hz;c->bw=c->state.bandwidth;return 0;
}
static int restore(void *p){
    ctx_t *c=p;
    assert(c->arb->held[0] && c->arb->held[3]);
    ++c->restores;
    if(c->fail_restore)return -1;
    c->state.hz=c->saved;c->state.bandwidth=c->bw;
    c->state.tuned_us=c->state.now_us;return 0;
}
int main(void){
    flux_arbiter_t a={0};
    ctx_t c={.state={.hz=146520000,.wide_half_hz=5000,.narrow_half_hz=2500,
                     .floor_dbm=-125,.settle_us=100},.arb=&a};
    const flux_virtual_signal_t sig={100000000,-45,0,0,0};
    flux_rf_t rf={&c.state,&sig,1};
    flux_radio_session_t s={0};
    flux_session_config_t cfg={100000000,10000,100,2,FLUX_RF_WIDE,1};
    int dbm=777;uint16_t index=777;
#define P() flux_session_poll(&s,&a,&rf,clock_us,snapshot,restore,&c,&dbm,&index)
    assert(flux_session_configure(&s,&cfg));
    assert(P()==FLUX_SESSION_IDLE);
    assert(flux_session_enable(&s,1));
    c.fail_save=1;
    assert(P()==FLUX_SESSION_ERROR && !a.held[0] && !a.held[3] && !s.epoch);
    c.fail_save=0;
    assert(P()==FLUX_SESSION_SCAN_STARTED && s.epoch==1 && c.saved==146520000);
    assert(!flux_session_configure(&s,&cfg));
    assert(P()==FLUX_SESSION_TUNED && c.state.hz==100000000);
    c.state.now_us+=100;
    assert(P()==FLUX_SESSION_SAMPLE && index==0 && dbm==-45);
    assert(P()==FLUX_SESSION_TUNED);
    assert(flux_session_request(&s,FLUX_RES_RF|FLUX_RES_AUDIO));
    assert(!flux_session_request(&s,FLUX_RES_RF));
    flux_lease_t bus={0},audio={0};
    assert(flux_lease_acquire(&a,FLUX_RES_BUS,&bus));
    assert(P()==FLUX_SESSION_BLOCKED && !s.foreground.id);
    assert(flux_lease_release(&a,&bus));
    c.fail_restore=1;
    assert(P()==FLUX_SESSION_ERROR && a.held[0] && !s.foreground.id);
    c.fail_restore=0;
    assert(P()==FLUX_SESSION_RESTORED && c.state.hz==146520000 && !a.held[0]);
    assert(index==0 && dbm==-45);
    assert(flux_lease_acquire(&a,FLUX_RES_AUDIO,&audio));
    assert(P()==FLUX_SESSION_BLOCKED && !a.held[0]);
    assert(flux_lease_release(&a,&audio));
    assert(P()==FLUX_SESSION_FOREGROUND && flux_lease_valid(&a,&s.foreground));
    assert(!flux_session_withdraw(&s));
    c.state.hz=443500000; /* operator changes frequency under foreground lease */
    assert(P()==FLUX_SESSION_FOREGROUND && c.state.hz==443500000);
    assert(flux_session_release(&s,&a));
    assert(P()==FLUX_SESSION_SCAN_STARTED && s.epoch==2 && c.saved==443500000);
    assert(P()==FLUX_SESSION_TUNED);
    assert(flux_session_request(&s,FLUX_RES_RF));
    assert(flux_session_withdraw(&s));
    assert(P()==FLUX_SESSION_RESTORED && c.state.hz==443500000);
    assert(P()==FLUX_SESSION_SCAN_STARTED && s.epoch==3);
    assert(P()==FLUX_SESSION_TUNED);
    c.state.now_us+=100;
    assert(P()==FLUX_SESSION_SAMPLE && index==0);
    assert(P()==FLUX_SESSION_TUNED);
    c.state.now_us+=100;
    assert(P()==FLUX_SESSION_SAMPLE && index==1);
    assert(P()==FLUX_SESSION_RESTORED && c.state.hz==443500000);
    assert(P()==FLUX_SESSION_SCAN_STARTED && s.epoch==4);
    assert(flux_session_enable(&s,0));
    assert(P()==FLUX_SESSION_RESTORED);
    assert(P()==FLUX_SESSION_IDLE && !a.held[0] && !a.held[3]);
    assert(flux_session_request(&s,FLUX_RES_RF));
    assert(P()==FLUX_SESSION_FOREGROUND);
    assert(flux_session_release(&s,&a) && P()==FLUX_SESSION_IDLE);
    return 0;
}
