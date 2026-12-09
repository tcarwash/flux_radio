/* Host-only foreground takeover scenario. SPDX-License-Identifier: MIT */
#include "rf_rx.h"
#include "../../c/common/flux_radio_session.h"

typedef struct {
    uint32_t event, hz, epoch, held_mask;
} flux_session_event_t;
typedef struct {
    flux_virtual_state_t rx;
    uint32_t saved_hz;
    flux_rf_bandwidth_t saved_bw;
    unsigned fail_restore;
} lab_t;
static uint32_t clock_us(void *p) {return (uint32_t)((lab_t*)p)->rx.now_us;}
static int snapshot(void *p) {
    lab_t *m=p;m->saved_hz=m->rx.hz;m->saved_bw=m->rx.bandwidth;return 0;
}
static int restore(void *p) {
    lab_t *m=p;
    if(m->fail_restore)return -1;
    m->rx.hz=m->saved_hz;m->rx.bandwidth=m->saved_bw;m->rx.tuned_us=m->rx.now_us;
    return 0;
}
/* Event codes 100+ represent external operator actions, not RF commands. */
int flux_session_lab(unsigned inject_fault,flux_session_event_t *out,unsigned capacity) {
    if(inject_fault>1 || !out || capacity<16) return 0;
    lab_t m={.rx={.hz=146520000,.floor_dbm=-125,.settle_us=100,
        .wide_half_hz=5000,.narrow_half_hz=2500}};
    flux_rf_t rf={&m.rx,0,0};
    flux_arbiter_t arb={0};flux_radio_session_t s={0};
    const flux_session_config_t cfg={100000000,5000,100,2,FLUX_RF_WIDE,1};
    unsigned n=0;int dbm,rc;uint16_t index;
#define RECORD(e) do { uint32_t mask=0; for(unsigned i=0;i<4;++i) if(arb.held[i])mask|=1u<<i; out[n++]=(flux_session_event_t){(uint32_t)(e),m.rx.hz,s.epoch,mask}; } while(0)
#define POLL(expected) do { rc=flux_session_poll(&s,&arb,&rf,clock_us,snapshot,restore,&m,&dbm,&index); if(rc!=(expected)) return 0; RECORD(rc); } while(0)
    if(!flux_session_configure(&s,&cfg) || !flux_session_enable(&s,1))return 0;
    POLL(FLUX_SESSION_SCAN_STARTED);
    POLL(FLUX_SESSION_TUNED);
    if(!flux_session_request(&s,FLUX_RES_RF|FLUX_RES_AUDIO))return 0;
    RECORD(100);
    if(inject_fault) {
        m.fail_restore=1;
        POLL(FLUX_SESSION_ERROR);
        m.fail_restore=0;
    }
    POLL(FLUX_SESSION_RESTORED);
    POLL(FLUX_SESSION_FOREGROUND);
    m.rx.hz=443500000;
    RECORD(101);
    if(!flux_session_release(&s,&arb))return 0;
    RECORD(102);
    POLL(FLUX_SESSION_SCAN_STARTED);
    POLL(FLUX_SESSION_TUNED);
    m.rx.now_us+=100;
    POLL(FLUX_SESSION_SAMPLE);
    if(!flux_session_enable(&s,0))return 0;
    POLL(FLUX_SESSION_RESTORED);
    POLL(FLUX_SESSION_IDLE);
    return (int)n;
#undef POLL
#undef RECORD
}
