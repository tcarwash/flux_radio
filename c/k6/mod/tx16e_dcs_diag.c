/* TX16E readback DIAGNOSTIC, deliberately NO RF PA enable.
 * Controlled conducted dummy-load even with PA=0 (TXON can leak RF).
 * Differentiate a DCS register *write* refusal from readback that
 * is not a scalar mirror of BANKED REG07 or two-halfword REG08.
 * No native firmware, calibration or unknown register writes.
 * Default inert. Source is independent of TX16E 4-state RF vector.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
#ifndef DCS_DIAG_BENCH_ENABLE
#define DCS_DIAG_BENCH_ENABLE 0
#endif
#ifndef DCS_DIAG_FIXTURE_ACK
#define DCS_DIAG_FIXTURE_ACK 0
#endif
#ifndef DCS_DIAG_WATCHDOG_ACK
#define DCS_DIAG_WATCHDOG_ACK 0
#endif
#if DCS_DIAG_BENCH_ENABLE && (!DCS_DIAG_FIXTURE_ACK || !DCS_DIAG_WATCHDOG_ACK)
#error "DCS diagnostic TXON requires dummy load and firmware watchdog"
#endif

#if DCS_DIAG_BENCH_ENABLE
static char *h4(char *out, uint16_t v) {
    static const char chars[]="0123456789abcdef";
    int j;
    for(j=12;j>=0;j-=4)*out++=chars[(v>>j)&15];
    return out;
}
static char *s(char *out,const char *src){while(*src)*out++=*src++;return out;}
#endif

int k6_main(const k6_api_t *api) {
    if(!api||api->abi!=1||api->level<3)return -3;
    if(api->fd_read(0)!=0x4829u)return -6;
#if !DCS_DIAG_BENCH_ENABLE
    api->say("dcsdiag inert: guarded bench required");
    return -9;
#else
    int keyed=0,ret=6;
    uint16_t old07=0,old51=0,r07=0,r51=0,r08=0;
    int w07=-1,w51=-1,w08a=-1,w08b=-1;
    char msg[60],*p=msg;
    if(api->rx_hz()!=433500000u||api->key_down())return -2;
    if(KM_RSSI_DBM(api->fd_read(0x67))>-90)return -7;
    if(api->tx_on(600u)!=0)return -5;
    keyed=1;
    if(api->tx_pa(0)!=0){ret=-12;goto done;}
    old07=api->fd_read(0x07);
    old51=api->fd_read(0x51);
    if(old51!=0){ret=-13;goto done;}
    w07=api->fd_write(0x07,0x0AD7u);r07=api->fd_read(0x07);
    w08a=api->fd_write(0x08,0x0813u);
    w08b=api->fd_write(0x08,0x8763u);
    r08=api->fd_read(0x08);
    w51=api->fd_write(0x51,0x8032u);r51=api->fd_read(0x51);
    if(w07<0||w51<0||w08a<0||w08b<0)ret=-14;
done:
    if(keyed){
        (void)api->tx_pa(0);
        if(api->fd_write(0x51,old51)!=0)ret=-15;
        if(api->fd_write(0x07,old07)!=0)ret=-15;
        api->tx_off();
    }
    p=s(p,"r07=");p=h4(p,r07);
    p=s(p," r51=");p=h4(p,r51);
    p=s(p," r08=");p=h4(p,r08);
    p=s(p," w=");*p++=(char)(w07==0?'1':'0');*p++=(char)(w08a==0?'1':'0');
    *p++=(char)(w08b==0?'1':'0');*p++=(char)(w51==0?'1':'0');
    *p=0;api->say(msg);
    return ret;
#endif
}
