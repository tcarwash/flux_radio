/* Portable RX survey, using the actual K6 RX MAP acquisition kernel.
 * 8 bins of 20 kHz, four 5-kHz candidates per bin, +/-80 kHz around
 * the current VFO. Receive only; bounded (<1 s of programmed settles).
 *
 * This is the short, display-independent RX MAP mode, NOT a copy of K6's
 * interactive chart/calibration module. Shares the same K6 algorithm:
 * quick ranking, properly settled peak/floor and a backend noise diagnostic.
 * Leave retune restoration to each radio's signed module host.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#define K6_MODULE_OPT z /* avoid Armv6-M libcall division in PIC RAM modules */
#include "../../c/common/flux_module_port.h"
#include "../../c/common/flux_module_rx.h"
#include "../../c/common/flux_rxmap_core.h"
#include "../../c/common/flux_module_view.h"

#define RX_BINS 8u
#define RX_BIN_HZ 20000u
#define RX_STEP_HZ 5000u
#define RX_START_OFFSET 80000u

static char *put(char *p,const char *s) {
    while(*s)*p++=*s++;
    return p;
}
static char *hex(char *p,uint32_t v,unsigned digits) {
    while(digits--)*p++="0123456789abcdef"[(v>>(digits*4u))&15u];
    return p;
}
static char *num(char *p,int v) {
    uint32_t u;
    if(v<0) { *p++='-'; u=(uint32_t)(-(int32_t)v); }
    else u=(uint32_t)v;
    static const uint32_t power[]={10000000u,1000000u,100000u,
                                    10000u,1000u,100u,10u,1u};
    int started=0;
    for(unsigned i=0;i<sizeof(power)/sizeof(power[0]);i++) {
        unsigned digit=0;
        while(u>=power[i]) {u-=power[i];digit++;}
        if(digit||started||i==7u) {
            *p++=(char)('0'+digit);
            started=1;
        }
    }
    return p;
}
static int allowed(uint32_t hz) {
    /* Conservative common amateur receive windows, deliberately smaller
     * than either radio's physical capabilities. Reject before tuning. */
    return (hz>=144080000u&&hz<=147920000u) ||
           (hz>=430080000u&&hz<=449920000u);
}
static int rx_survey(const radio_api_t *api) {
    if(!api||!api->rx_hz||!api->say||!api->ms)return -1;
    flux_rx_hal_t rx;
    if(!flux_module_rx_bind(api,&rx,FLUX_RX_SCAN|FLUX_RX_NOISE_DIAG))
        return -1;
    const uint32_t center=api->rx_hz();
    if(!allowed(center)) {
        api->say("RXMAP unsupported VFO range");
        return -4;
    }
    const uint32_t start=center-RX_START_OFFSET;
    unsigned signals=0;
    char line[60],*p;
    p=put(line,"RXMAP center=");
    p=hex(p,center,8);*p=0;api->say(line);
    flux_module_view_title(api,"RX SURVEY");
    flux_module_view_line(api,1,"SCANNING  KEY: STOP");
    flux_module_view_progress(api,0,RX_BINS);
    (void)flux_module_view_flush(api);
    uint32_t begin=api->ms();
    for(unsigned bin=0;bin<RX_BINS;bin++) {
        flux_rxmap_bin_t m;
        uint32_t hz=start+bin*RX_BIN_HZ;
        int rc=flux_rxmap_measure_bin(
            &rx,hz,RX_STEP_HZ,4u,1,3000u,12000u,
            flux_module_action_cancel,(void *)api,&m);
        if(rc) {
            flux_module_view_line(api,1,rc==-2?"STOPPED":"RX FAILED");
            flux_module_view_progress(api,0,0);
            (void)flux_module_view_flush(api);
            return rc;
        }
        if(m.peak_dbm>=m.floor_dbm+10)signals++;
        p=put(line,"B ");
        p=hex(p,hz+m.strongest_step*RX_STEP_HZ,8);
        p=put(p," pk=");p=num(p,m.peak_dbm);
        p=put(p," fl=");p=num(p,m.floor_dbm);
        *p=0;api->say(line);
        flux_module_view_line(api,2,line);
        flux_module_view_progress(api,bin+1,RX_BINS);
        (void)flux_module_view_flush(api);
    }
    p=put(line,"RXMAP hits=");
    p=num(p,(int)signals);
    p=put(p," elapsed=");
    p=num(p,(int)(api->ms()-begin));
    *p=0;api->say(line);
    flux_module_view_line(api,1,"DONE  KEY: BACK");
    flux_module_view_line(api,3,line);
    (void)flux_module_view_flush(api);
    return (int)signals;
}
FLUX_PORTABLE_MODULE(rx_survey)
