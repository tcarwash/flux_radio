/* RF LIMITS across Flux radio backends: the SAME original K6 receive
 * settle/RSSI/status-diagnostic comparison kernel in c/common/flux_rf_limits_core.h.
 *
 * The K6's full RF LIMITS bench survey probes out-of-band frequencies.
 * This constrained portable module intentionally examines only the three
 * common in-range VHF/1.25m/UHF centers (and current RX if in range).
 * Unsupported hardware claims (PLL lock, gain, RX sensitivity) are NOT
 * inferred from REG0C or RSSI. No TX, register write or GPIO access.
 * Synchronous bounded scan; exit and original RX are always restored.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#include "../../c/common/flux_module_port.h"
#include "../../c/common/flux_module_rx.h"
#include "../../c/common/flux_module_view.h"
#include "../../c/common/flux_rf_limits_core.h"

#define N_FREQ 3u
static const uint32_t k_hz[N_FREQ]={145000000u,223500000u,433500000u};
static int allowed(uint32_t hz) {
    return (hz>=108000000u && hz<=173970000u) ||
           (hz>=220000000u && hz<=259970000u) ||
           (hz>=400000000u && hz<=519970000u);
}
static char *put(char *p,const char *s) {
    while(*s)*p++=*s++;
    return p;
}
static char *hex(char *p,uint32_t v,unsigned digits) {
    while(digits--)*p++="0123456789abcdef"[(v>>(4u*digits))&15u];
    return p;
}
static char *dec(char *p,uint32_t v) {
    static const uint32_t pow10[]={1000000000u,100000000u,10000000u,
        1000000u,100000u,10000u,1000u,100u,10u,1u};
    int written=0;
    for(unsigned i=0;i<10;i++) {
        unsigned d=0;
        while(v>=pow10[i]) {v-=pow10[i];d++;}
        if(d||written||i==9){*p++=(char)('0'+d);written=1;}
    }
    return p;
}
static char *signed_dec(char *p,int v) {
    if(v<0) { *p++='-';v=-v; }
    return dec(p,(uint32_t)v);
}
static int rf_limits(const radio_api_t *api) {
    if(!api||!api->say||!api->rx_hz)return -1;
    flux_rx_hal_t rx;
    if(!flux_module_rx_bind(api,&rx,FLUX_RX_ID))return -1;
    uint16_t chip=rx.device_id(rx.ctx);
    if(!flux_rx_has(&rx,FLUX_RX_SCAN|FLUX_RX_STATUS_DIAG|
                          FLUX_RX_WIDE_STATE|FLUX_RX_DIAG_CHECK) ||
       !rx.diagnostics_valid(rx.ctx)) {
        api->say("rf limits: unknown chip");
        return -4;
    }
    uint32_t prior=api->rx_hz();
    if(!allowed(prior) || !rx.supports_hz(rx.ctx,prior)) {
        api->say("rf limits: unsupported VFO");
        return -4;
    }
    const int wide=rx.wide_enabled(rx.ctx);
    char line[70],*p;
    p=hex(put(line,"rf chip="),chip,4);
    *p=0;api->say(line);
    flux_module_view_title(api,"RF LIMITS");
    flux_module_view_line(api,1,"RX ONLY / 3 BANDS");
    (void)flux_module_view_flush(api);
    int result=0;
    /* Original VFO was admitted before touching RF. No out-of-band
     * tune is ever performed, including if a future catalog changes. */
    for(unsigned i=0;i<N_FREQ+1u;i++) {
        uint32_t hz = i==0 ? prior : k_hz[i-1u];
        if(!allowed(hz) || !rx.supports_hz(rx.ctx,hz) ||
           hz>UINT32_MAX-30000u || !rx.supports_hz(rx.ctx,hz+30000u))
            {result=-11;break;}
        if(flux_module_action_cancel((void *)api)) {result=-2;break;}
        uint16_t status,nearby;
        int signal=flux_rf_limits_read_at(&rx,hz,&status);
        int reference=flux_rf_limits_read_at(&rx,hz+30000u,&nearby);
        p=put(line,"rf hz=");
        p=dec(p,hz);
        p=hex(put(p," st="),status,4);
        p=hex(put(p," refst="),nearby,4);
        p=signed_dec(put(p," r="),signal);
        p=signed_dec(put(p," ref="),reference);
        *p=0;api->say(line);
        flux_module_view_line(api,2,line);
        flux_module_view_progress(api,i+1u,N_FREQ+1u);
        (void)flux_module_view_flush(api);
    }
    /* Original module restores receiver selection itself on *all*
     * bounded exits. This is also safe with the U2M host restore. */
    rx.tune(rx.ctx,prior,wide);
    api->say(result?"rf limits stopped":"rf limits complete");
    flux_module_view_line(api,1,result?"STOPPED":"DONE");
    (void)flux_module_view_flush(api);
    return result;
}
FLUX_PORTABLE_MODULE(rf_limits)
