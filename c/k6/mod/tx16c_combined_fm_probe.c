/* TX-16C: two internally independent B-chip FM sources under one keyed RF.
 * Default is INERT. PA-ON requires known load, 1800-ms watchdog,
 * hash-pinned module, one-shot host transaction and verified restoration.
 *
 * Joint-source hypothesis: REG_70/71 high audio tone (1100 Hz) and
 * REG_51/07 low CTCSS (100 Hz) simultaneously produce two distinguishable
 * FM-discriminator components on the SAME complex RF carrier.
 *
 * Eight fixed 185ms source windows:
 *   0 OFF, 1 HIGH, 2 BOTH, 3 LOW, 4 BOTH,
 *   5 HIGH, 6 OFF, 7 OFF/guard.
 * All source changes occur with TXON and PA held constant.
 * REG_38/39 PLL, REG_30 TX state, MICIN, FSK FIFO untouched.
 *
 * SPDX-License-Identifier: MIT
 */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"

#ifndef TX16C_BENCH_ENABLE
#define TX16C_BENCH_ENABLE 0
#endif
#ifndef TX16C_RF_ENABLE
#define TX16C_RF_ENABLE 0
#endif
#ifndef TX16C_FIXTURE_ACK
#define TX16C_FIXTURE_ACK 0
#endif
#ifndef TX16C_WATCHDOG_ACK
#define TX16C_WATCHDOG_ACK 0
#endif
#ifndef TX16C_HZ
#define TX16C_HZ 433500000u
#endif
#if TX16C_RF_ENABLE && (!TX16C_BENCH_ENABLE || !TX16C_FIXTURE_ACK || !TX16C_WATCHDOG_ACK)
#error "TX16C RF needs bench, independent watchdog and dummy-load ack"
#endif
#if TX16C_RF_ENABLE && TX16C_HZ != 433500000u
#error "TX16C RF only on tested 433.500-MHz conducted fixture"
#endif

#define REG_CTCSS 0x51u
#define REG_CT_FREQ 0x07u
#define REG_TONE_GAIN 0x70u
#define REG_TONE_FREQ 0x71u
#define REG_CT_THRESH 0x52u
#define REG_RSSI 0x67u
#define NUM_STEPS 8u
#define STEP_US 185000u
#define STARTUP_US 60000u
#define WATCHDOG_MS 1800u
#define HIGH_TONE_WORD 11356u
#define HIGH_TONE_ON (0x8000u | (24u<<8))
#define CTCSS_WORD 2064u
#define CTCSS_ON (0x9000u | 0x32u)
#define TAIL_BANK_WORD 0x21cdu

#if TX16C_BENCH_ENABLE
/* 1 = high REG70/71 source, 2 = low REG51/07 source */
static const uint8_t SOURCE_MASK[NUM_STEPS]={0u,1u,3u,2u,3u,1u,0u,0u};

static int revert(const k6_api_t *api,uint8_t reg,uint16_t original) {
    if(api->fd_write(reg,original)!=0) return -1;
    return api->fd_read(reg)==original ? 0:-1;
}
#endif

int k6_main(const k6_api_t *api) {
    if(!api || api->abi!=1 || api->level<3) return -3;
    if(api->fd_read(0)!=0x4829u) return -6;
#if !TX16C_BENCH_ENABLE
    api->say("tx16c disabled; bench required");
    return -9;
#else
    int result=(int)NUM_STEPS,keyed=0;
    uint16_t prior07=0,prior51=0,prior52=0,prior70=0,prior71=0;
    unsigned step,k;
    if(api->rx_hz()!=TX16C_HZ) return -2;
    if(api->key_down()) return -4;
    if(KM_RSSI_DBM(api->fd_read(REG_RSSI))>-90) return -7;
    api->delay_us(50000);
    if(KM_RSSI_DBM(api->fd_read(REG_RSSI))>-90) return -7;

    if(api->tx_on(WATCHDOG_MS)!=0) return -5;
    keyed=1;
    if(api->tx_pa(0)!=0) {result=-12;goto done;}
    prior07=api->fd_read(REG_CT_FREQ);
    prior51=api->fd_read(REG_CTCSS);
    prior52=api->fd_read(REG_CT_THRESH);
    prior70=api->fd_read(REG_TONE_GAIN);
    prior71=api->fd_read(REG_TONE_FREQ);
    if(prior51!=0) {result=-13;goto done;}

    if(api->fd_write(REG_CTCSS,0)!=0 ||
       api->fd_write(REG_TONE_GAIN,0)!=0 ||
       api->fd_write(REG_CT_FREQ,TAIL_BANK_WORD)!=0 ||
       api->fd_write(REG_TONE_FREQ,HIGH_TONE_WORD)!=0) {
        result=-12;goto done;
    }
    api->delay_us(STARTUP_US);
    if(api->key_down()) {result=-4;goto done;}
#if TX16C_RF_ENABLE
    if(api->tx_pa(1)!=0) {result=-12;goto done;}
#endif
    for(step=0;step<NUM_STEPS;step++) {
        uint8_t flags=SOURCE_MASK[step];
        if(api->key_down()) {result=-4;break;}
#if !TX16C_RF_ENABLE
        if(api->tx_pa(0)<0) {result=-12;break;}
#endif
        if(flags&1u) {
            if(api->fd_write(REG_TONE_GAIN,HIGH_TONE_ON)!=0) {
                result=-12;break;
            }
        } else {
            if(api->fd_write(REG_TONE_GAIN,0u)!=0) {
                result=-12;break;
            }
        }
        if(flags&2u) {
            if(api->fd_write(REG_CT_FREQ,CTCSS_WORD)!=0 ||
               api->fd_write(REG_CTCSS,CTCSS_ON)!=0) {
                result=-12;break;
            }
        } else if(api->fd_write(REG_CTCSS,0)!=0) {
            result=-12;break;
        }
        for(k=0;k<STEP_US/5000u;k++) {
            if(api->key_down()) {result=-4;break;}
            api->delay_us(5000u);
        }
        if(result!=(int)NUM_STEPS) break;
    }

done:
    if(keyed) {
        (void)api->tx_pa(0);
        if(revert(api,REG_CTCSS,0)!=0) result=-14;
        if(revert(api,REG_TONE_GAIN,prior70)!=0) result=-14;
        if(revert(api,REG_TONE_FREQ,prior71)!=0) result=-14;
        if(revert(api,REG_CT_FREQ,prior07)!=0) result=-14;
        if(revert(api,REG_CT_THRESH,prior52)!=0) result=-14;
        if(revert(api,REG_CTCSS,prior51)!=0) result=-14;
        api->tx_off();
    }
    if(result==(int)NUM_STEPS)
        api->say("tx16c 8 steps: FM high/low/both complete");
    else api->say("tx16c abort; sources and TX released");
    return result;
#endif
}
