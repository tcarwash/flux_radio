/* TX-16D: physically discriminate BK4829 subaudio oscillator phase memory.
 * Hypotheses: while CTCSS modulation is gated OFF via REG_51, its
 * internal oscillator (a) free-runs, (b) freezes, or (c) restarts
 * with fixed phase when enabled.
 * REG_07 is constant 2064 (100-Hz CTCSS), REG_51 toggles 0 / 0x9032.
 *
 * One 1,800-ms conducted TX lease, PA constant, no PLL/MICIN/FSK writes.
 * Three holdout re-enables at deliberately noncommensurate OFF gaps.
 * Default build inert. Explicit bench, dummy-load and watchdog ACK
 * required for RF-on. Source tests and RF scorer frozen before live TX.
 * SPDX-License-Identifier: MIT
 */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
#ifndef TX16D_BENCH_ENABLE
#define TX16D_BENCH_ENABLE 0
#endif
#ifndef TX16D_RF_ENABLE
#define TX16D_RF_ENABLE 0
#endif
#ifndef TX16D_FIXTURE_ACK
#define TX16D_FIXTURE_ACK 0
#endif
#ifndef TX16D_WATCHDOG_ACK
#define TX16D_WATCHDOG_ACK 0
#endif
#ifndef TX16D_HZ
#define TX16D_HZ 433500000u
#endif
#if TX16D_RF_ENABLE && (!TX16D_BENCH_ENABLE || !TX16D_FIXTURE_ACK || !TX16D_WATCHDOG_ACK)
#error "TX16D RF requires bench, confirmed dummy load and watchdog"
#endif
#if TX16D_HZ != 433500000u
#error "TX16D only permitted at the known conducted 433.500-MHz fixture"
#endif
#define REG_CT_FREQ 0x07u
#define REG_CT_GAIN 0x51u
#define REG_CT_THRESH 0x52u
#define REG_TONE_GAIN 0x70u
#define REG_TONE_FREQ 0x71u
#define REG_RSSI 0x67u
#define CTCSS_WORD 2064u
#define CTCSS_ON 0x9032u
#define TAIL_BANK_WORD 0x21cdu
#define GATES 4u
#define LEASE_MS 1800u
#define PREP_US 60000u
#define ON0_US 210000u
#define ON_US 167000u
#define GUARD_US 120000u

#if TX16D_BENCH_ENABLE
static const uint32_t OFF_US[GATES]={57000u,73000u,89000u,111000u};
static int restore(const k6_api_t *api,uint8_t reg,uint16_t old) {
  return api->fd_write(reg,old)==0 && api->fd_read(reg)==old ? 0 : -1;
}
static int delay_checked(const k6_api_t *api, uint32_t us) {
    /* Avoid repeated key-scanner timing distortion: each scan needs
     * about 60 us on real MCU. The firmware lease remains active. */
    if(api->key_down())return -4;
    api->delay_us(us);
    if(api->key_down())return -4;
    return 0;
}
#endif

int k6_main(const k6_api_t *api) {
    if(!api || api->abi!=1 || api->level<3)return -3;
    if(api->fd_read(0)!=0x4829u)return -6;
#if !TX16D_BENCH_ENABLE
    api->say("tx16d disabled; guarded bench required");
    return -9;
#else
    int ret=9,keyed=0,snapshot=0;
    uint16_t old07=0,old51=0,old52=0,old70=0,old71=0;
    unsigned i;
    if(api->rx_hz()!=TX16D_HZ || api->key_down())return -2;
    if(KM_RSSI_DBM(api->fd_read(REG_RSSI))>-90)return -7;
    api->delay_us(50000u);
    if(KM_RSSI_DBM(api->fd_read(REG_RSSI))>-90)return -7;
    if(api->tx_on(LEASE_MS)!=0)return -5;
    keyed=1;
    if(api->tx_pa(0)!=0){ret=-12;goto done;}
    old07=api->fd_read(REG_CT_FREQ);
    old51=api->fd_read(REG_CT_GAIN);
    old52=api->fd_read(REG_CT_THRESH);
    old70=api->fd_read(REG_TONE_GAIN);
    old71=api->fd_read(REG_TONE_FREQ);
    snapshot=1;
    if(old51!=0){ret=-13;goto done;}
    if(api->fd_write(REG_CT_GAIN,0)!=0 ||
       api->fd_write(REG_CT_FREQ,TAIL_BANK_WORD)!=0 ||
       api->fd_write(REG_CT_FREQ,CTCSS_WORD)!=0) {
       ret=-12;goto done;
    }
    if(delay_checked(api,PREP_US)!=0){ret=-4;goto done;}
    if(api->fd_write(REG_CT_GAIN,CTCSS_ON)!=0 ||
       api->fd_read(REG_CT_GAIN)!=CTCSS_ON){ret=-14;goto done;}
#if TX16D_RF_ENABLE
    if(api->tx_pa(1)!=0){ret=-12;goto done;}
#endif
    if(delay_checked(api,ON0_US)!=0){ret=-4;goto done;}
    for(i=0;i<GATES;i++){
        if(api->fd_write(REG_CT_GAIN,0)!=0 ||
           api->fd_read(REG_CT_GAIN)!=0){ret=-14;goto done;}
        if(delay_checked(api,OFF_US[i])!=0){ret=-4;goto done;}
        if(api->fd_write(REG_CT_GAIN,CTCSS_ON)!=0 ||
           api->fd_read(REG_CT_GAIN)!=CTCSS_ON){ret=-14;goto done;}
        if(delay_checked(api,ON_US)!=0){ret=-4;goto done;}
    }
    if(api->fd_write(REG_CT_GAIN,0)!=0 ||
       api->fd_read(REG_CT_GAIN)!=0){ret=-14;goto done;}
    if(delay_checked(api,GUARD_US)!=0){ret=-4;goto done;}
done:
    if(keyed){
        (void)api->tx_pa(0);
        if(snapshot){
            if(restore(api,REG_CT_GAIN,0)!=0)ret=-15;
            if(restore(api,REG_CT_FREQ,old07)!=0)ret=-15;
            if(restore(api,REG_CT_THRESH,old52)!=0)ret=-15;
            if(restore(api,REG_TONE_GAIN,old70)!=0)ret=-15;
            if(restore(api,REG_TONE_FREQ,old71)!=0)ret=-15;
            if(restore(api,REG_CT_GAIN,old51)!=0)ret=-15;
        }
        api->tx_off();
    }
    if(ret==9)api->say("tx16d n=9 subaudio phase-gate complete");
    else api->say("tx16d abort; TX off and CT restored");
    return ret;
#endif
}
