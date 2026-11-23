/* TX-16B: independent CTCSS modulation GAIN transfer / dynamic write probe.
 *
 * CTCSS frequency remains 100 Hz (REG_07=2064 primary).
 * REG_51[6:0] is programmed in eight ~185ms plateaus:
 * gain 0 (disabled), 8,16,32,50,64,32,0 (disabled).
 * PA is KEYED once and constant. No changing REG_07, REG_70/71
 * main oscillator, 0x38/39 PLL, MICIN, FSK FIFO, 0x30 TX state.
 * Peak gain64 is below the stock permitted 7-bit CTCSS gain limit.
 *
 * Default INERT; an RF-armed image requires bench, dummy-load and
 * watchdog acknowledgment, 433.500MHz fixture, 1800ms TX lease.
 * SPDX-License-Identifier: MIT
 */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
#ifndef TX16B_BENCH_ENABLE
#define TX16B_BENCH_ENABLE 0
#endif
#ifndef TX16B_RF_ENABLE
#define TX16B_RF_ENABLE 0
#endif
#ifndef TX16B_FIXTURE_ACK
#define TX16B_FIXTURE_ACK 0
#endif
#ifndef TX16B_WATCHDOG_ACK
#define TX16B_WATCHDOG_ACK 0
#endif
#ifndef TX16B_HZ
#define TX16B_HZ 433500000u
#endif
#if TX16B_RF_ENABLE && (!TX16B_BENCH_ENABLE || !TX16B_FIXTURE_ACK || !TX16B_WATCHDOG_ACK)
#error "TX16B RF requires confirmed load, RF bench and watchdog"
#endif
#if TX16B_RF_ENABLE && TX16B_HZ != 433500000u
#error "TX16B RF only permitted on tested 433.500MHz conducted fixture"
#endif

#define REG_CT_FREQ 0x07u
#define REG_CT_GAIN 0x51u
#define REG_TONE_GAIN 0x70u
#define REG_TONE_FREQ 0x71u
#define REG_CT_THRESH 0x52u
#define N_STEPS 8u
#define STEP_US 185000u
#define PREP_US 60000u
#define MAX_TX_MS 1800u

#if TX16B_BENCH_ENABLE
static const uint8_t GAIN[N_STEPS]={0u,8u,16u,32u,50u,64u,32u,0u};
static int restore(const k6_api_t *api,uint8_t r,uint16_t value) {
    if(api->fd_write(r,value)!=0) return -1;
    return api->fd_read(r)==value?0:-1;
}
#endif

int k6_main(const k6_api_t *api) {
    if(!api || api->abi!=1 || api->level<3) return -3;
    if(api->fd_read(0)!=0x4829u) return -6;
#if !TX16B_BENCH_ENABLE
    api->say("tx16b disabled; bench image needed");
    return -9;
#else
    int ret=(int)N_STEPS,keyed=0;
    uint16_t saved07=0,saved51=0,saved52=0,saved70=0,saved71=0;
    unsigned step,k;
    if(api->rx_hz()!=TX16B_HZ) return -2;
    if(api->key_down()) return -4;
    if(KM_RSSI_DBM(api->fd_read(0x67))>-90) return -7;
    api->delay_us(50000u);
    if(KM_RSSI_DBM(api->fd_read(0x67))>-90) return -7;
    if(api->tx_on(MAX_TX_MS)!=0) return -5;
    keyed=1;
    if(api->tx_pa(0)!=0) {ret=-12;goto done;}
    saved07=api->fd_read(REG_CT_FREQ);
    saved51=api->fd_read(REG_CT_GAIN);
    saved52=api->fd_read(REG_CT_THRESH);
    saved70=api->fd_read(REG_TONE_GAIN);
    saved71=api->fd_read(REG_TONE_FREQ);
    if(saved51!=0) {ret=-13;goto done;}
    if(api->fd_write(REG_CT_GAIN,0)!=0 ||
       api->fd_write(REG_CT_FREQ,2064u)!=0) {
        ret=-12;goto done;
    }
    api->delay_us(PREP_US);
#if TX16B_RF_ENABLE
    if(api->tx_pa(1)!=0) {ret=-12;goto done;}
#endif
    for(step=0;step<N_STEPS;step++) {
        if(api->key_down()) {ret=-4;break;}
#if !TX16B_RF_ENABLE
        if(api->tx_pa(0)<0) {ret=-12;break;}
#endif
        if(api->fd_write(REG_CT_GAIN,GAIN[step]?
                         (uint16_t)(0x9000u|GAIN[step]):0u)!=0) {
            ret=-12;break;
        }
        for(k=0;k<STEP_US/5000u;k++) {
            if(api->key_down()) {ret=-4;break;}
            api->delay_us(5000u);
        }
        if(ret!=(int)N_STEPS) break;
    }
done:
    if(keyed) {
        (void)api->tx_pa(0);
        if(restore(api,REG_CT_GAIN,0)!=0) ret=-14;
        if(restore(api,REG_CT_FREQ,saved07)!=0) ret=-14;
        if(restore(api,REG_CT_THRESH,saved52)!=0) ret=-14;
        if(restore(api,REG_TONE_GAIN,saved70)!=0) ret=-14;
        if(restore(api,REG_TONE_FREQ,saved71)!=0) ret=-14;
        if(restore(api,REG_CT_GAIN,saved51)!=0) ret=-14;
        api->tx_off();
    }
    if(ret==(int)N_STEPS) api->say("tx16b 8 CTCSS gain steps complete");
    else api->say("tx16b abort; CT and PA off");
    return ret;
#endif
}
