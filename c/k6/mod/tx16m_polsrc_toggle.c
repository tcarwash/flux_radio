/* TX16M: DCS REG51 polarity as ONE-register binary FM source.
 *
 * Tested hypothesis: a constant raw 23-bit all-one DCS word
 * 0x7FFFFF (REG08 low 0x0FFF, high 0x87FF) produces two
 * opposite FM deviation levels when REG51 bit13 is toggled:
 * normal 0x8032 / inverted 0xA032. This avoids the
 * two extra REG08 halfword writes on every TX16K/L bit.
 *
 * Continuous PA-on with source controls and four alternate
 * polarity bursts at commanded 10/5/2.5/1.25ms intervals.
 * This is a spectral waveform-bandwidth test, NOT a binary
 * message or bit-error-rate demonstration. The source
 * modulation rate is approximate: FD write/key checks
 * consume additional microseconds per state. Offline
 * receiver searches separately bounded modulation bands.
 *
 * Default INERT. RF-on requires bench+dummy-load+watchdog
 * compile acknowledgements and fixed 433.500-MHz fixture.
 * SPDX-License-Identifier: MIT
 */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
#ifndef TX16M_BENCH_ENABLE
#define TX16M_BENCH_ENABLE 0
#endif
#ifndef TX16M_RF_ENABLE
#define TX16M_RF_ENABLE 0
#endif
#ifndef TX16M_FIXTURE_ACK
#define TX16M_FIXTURE_ACK 0
#endif
#ifndef TX16M_WATCHDOG_ACK
#define TX16M_WATCHDOG_ACK 0
#endif
#ifndef TX16M_HZ
#define TX16M_HZ 433500000u
#endif
#if TX16M_RF_ENABLE && (!TX16M_BENCH_ENABLE || !TX16M_FIXTURE_ACK || !TX16M_WATCHDOG_ACK)
#error "TX16M physical RF requires dummy-load/watchdog bench ACK"
#endif
#if TX16M_HZ != 433500000u
#error "TX16M only supports known conducted 433.500MHz RF fixture"
#endif
#define DCS_REG_CLOCK 0x07u
#define DCS_REG_WORD 0x08u
#define DCS_REG_CTRL 0x51u
#define DCS_NORMAL 0x8032u
#define DCS_INVERTED 0xA032u
#define LEASE_MS 1800u
#define PREP_US 60000u
#define OFF_START_US 60000u
#define CTRL_US 160000u
#define OFF_END_US 60000u
#define N_BURSTS 4u
#define TOTAL_TOGGLES 88u

#if TX16M_BENCH_ENABLE
typedef struct {uint8_t n;uint32_t us;} burst_t;
static const burst_t BURSTS[N_BURSTS]={
    {12u,10000u}, {20u,5000u},
    {24u,2500u}, {32u,1250u},
};
static const uint16_t CTRLS[4]={DCS_NORMAL,DCS_INVERTED,DCS_NORMAL,DCS_INVERTED};
static int verified(const k6_api_t*api,uint8_t reg,uint16_t value){
    return api->fd_write(reg,value)==0 && api->fd_read(reg)==value ? 0:-1;
}
static int wait_key(const k6_api_t*api,uint32_t us){
    if(api->key_down()) return -4;
    api->delay_us(us);
    return api->key_down() ? -4:0;
}
#endif

int k6_main(const k6_api_t*api){
    if(!api || api->abi!=1 || api->level<3)return -3;
    if(api->fd_read(0)!=0x4829u)return -6;
#if !TX16M_BENCH_ENABLE
    api->say("tx16m inert; bench mode required");
    return -9;
#else
    unsigned i,j;
    int ret=TOTAL_TOGGLES,keyed=0,snapshot=0;
    uint16_t old51=0,old52=0,old70=0,old71=0;
    if(api->rx_hz()!=TX16M_HZ || api->key_down())return -2;
    if(KM_RSSI_DBM(api->fd_read(0x67))>-90)return -7;
    api->delay_us(50000u);
    if(KM_RSSI_DBM(api->fd_read(0x67))>-90)return -7;
    if(api->tx_on(LEASE_MS)!=0)return -5;
    keyed=1;
    if(api->tx_pa(0)!=0){ret=-12;goto done;}
    old51=api->fd_read(DCS_REG_CTRL);
    old52=api->fd_read(0x52u);
    old70=api->fd_read(0x70u);
    old71=api->fd_read(0x71u);
    snapshot=1;
    if(old51!=0){ret=-13;goto done;}

    if(verified(api,DCS_REG_CTRL,0)!=0 ||
       api->fd_write(DCS_REG_CLOCK,0x0AD7u)!=0 ||
       api->fd_write(DCS_REG_WORD,0x0FFFu)!=0 ||
       api->fd_write(DCS_REG_WORD,0x87FFu)!=0){
        ret=-14;goto done;
    }
    if(wait_key(api,PREP_US)!=0){ret=-4;goto done;}
#if TX16M_RF_ENABLE
    if(api->tx_pa(1)!=0){ret=-12;goto done;}
#endif
    if(wait_key(api,OFF_START_US)!=0){ret=-4;goto done;}

    /* Distinct long source controls: two repeats of each FM sign. */
    for(i=0;i<4u;i++){
        if(verified(api,DCS_REG_CTRL,CTRLS[i])!=0){
            ret=-14;goto done;
        }
        if(wait_key(api,CTRL_US)!=0){ret=-4;goto done;}
    }
    /* Each *symbol* uses only ONE REG51 write, no REG08.
     * No per-bit REG51 readback: real RF is the independent
     * proof of signed source modulation at fast rates.
     * Verify last control word after each finite burst.
     */
    for(i=0;i<N_BURSTS;i++){
        for(j=0;j<BURSTS[i].n;j++){
            uint16_t word=(j&1u) ? DCS_INVERTED:DCS_NORMAL;
            if(api->fd_write(DCS_REG_CTRL,word)!=0){
                ret=-14;goto done;
            }
            if(wait_key(api,BURSTS[i].us)!=0){ret=-4;goto done;}
        }
        if(api->fd_read(DCS_REG_CTRL)!=DCS_INVERTED){
            ret=-14;goto done;
        }
    }
    if(verified(api,DCS_REG_CTRL,0)!=0){ret=-14;goto done;}
    if(wait_key(api,OFF_END_US)!=0){ret=-4;goto done;}

done:
    if(keyed){
        (void)api->tx_pa(0);
        if(snapshot){
            if(verified(api,DCS_REG_CTRL,0)!=0)ret=-15;
            /* B-chip REG07 and REG08 are banked/non-scalar-readback;
             * TXOFF/core RX setup restores their normal behavior. */
            if(verified(api,0x52u,old52)!=0)ret=-15;
            if(verified(api,0x70u,old70)!=0)ret=-15;
            if(verified(api,0x71u,old71)!=0)ret=-15;
            if(verified(api,DCS_REG_CTRL,old51)!=0)ret=-15;
        }
        api->tx_off();
    }
    api->say(ret==TOTAL_TOGGLES ?
             "tx16m 88 DCS polarity toggles complete" :
             "tx16m abort; DCS TX released");
    return ret;
#endif
}
