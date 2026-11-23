/* Flux TX16H: prospective global DCS serializer bit-clock continuity.
 * At 134.4bps, change REG08 words mid-frame at 95, 48, and 30ms.
 * Test five distinct raw words (three previously confirmed + two novel
 * non-Golay 23-bit words) against one PILOT-calibrated global bit clock.
 *
 * Only 30ms states exploratory; 48ms states have precommitted locked-phase
 * decoder and 6/8 threshold. No carrier IQ phase/amplitude claim.
 *
 * DEFAULT INERT. One dummy-loaded 433.500MHz TX lease, PA held on for
 * 1479ms, watchdog 1800ms, then restore RFIC scalar state and TX off.
 * Source SHA and prospective RF scorer must be pinned before live TX.
 * SPDX-License-Identifier: MIT
 */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
#ifndef TX16H_BENCH_ENABLE
#define TX16H_BENCH_ENABLE 0
#endif
#ifndef TX16H_RF_ENABLE
#define TX16H_RF_ENABLE 0
#endif
#ifndef TX16H_FIXTURE_ACK
#define TX16H_FIXTURE_ACK 0
#endif
#ifndef TX16H_WATCHDOG_ACK
#define TX16H_WATCHDOG_ACK 0
#endif
#ifndef TX16H_HZ
#define TX16H_HZ 433500000u
#endif
#if TX16H_RF_ENABLE && (!TX16H_BENCH_ENABLE || !TX16H_FIXTURE_ACK || !TX16H_WATCHDOG_ACK)
#error "TX16H RF requires confirmed conducted dummy load and watchdog"
#endif
#if TX16H_HZ != 433500000u
#error "TX16H conducted RF fixture frequency is fixed 433500000Hz"
#endif

#define REG_CT_FREQ 0x07u
#define REG_DCS_DATA 0x08u
#define REG_CT_CTRL 0x51u
#define REG_CT_THRESH 0x52u
#define TX_LEASE_MS 1800u
#define DCS_BAUD_WORD 0x0AD7u
#define DCS_ON 0x8032u
#define N_STATES 18u

#if TX16H_BENCH_ENABLE
typedef struct {uint16_t low,high;uint32_t dwell_us;} dcs_state_t;
/* P = 0x763813; A = 0x2eaa77; B = 0x0f4a48;
 * C = 0x5b1b33; D = 0x3dacd2. Source order is explicitly
 * different from the two earlier confirmed TX16F/TX16G sequences.
 */
static const dcs_state_t STATES[N_STATES]={
    {0x0813u,0x8763u,220000u}, /*  0 PILOT P */
    {0x0b33u,0x85b1u,185000u}, /*  1 heldout C */
    {0x0cd2u,0x83dau,185000u}, /*  2 heldout D */
    {0x0a77u,0x82eau, 95000u}, /*  3 medium A */
    {0x0a48u,0x80f4u, 95000u}, /*  4 medium B */
    {0x0b33u,0x85b1u, 95000u}, /*  5 medium C */
    {0x0cd2u,0x83dau, 48000u}, /*  6 short D */
    {0x0a77u,0x82eau, 48000u}, /*  7 short A */
    {0x0b33u,0x85b1u, 48000u}, /*  8 short C */
    {0x0a48u,0x80f4u, 48000u}, /*  9 short B */
    {0x0cd2u,0x83dau, 48000u}, /* 10 short D */
    {0x0a48u,0x80f4u, 48000u}, /* 11 short B */
    {0x0a77u,0x82eau, 48000u}, /* 12 short A */
    {0x0b33u,0x85b1u, 48000u}, /* 13 short C */
    {0x0a48u,0x80f4u, 30000u}, /* 14 micro B exploratory */
    {0x0cd2u,0x83dau, 30000u}, /* 15 micro D exploratory */
    {0x0a77u,0x82eau, 30000u}, /* 16 micro A exploratory */
    {0x0b33u,0x85b1u, 30000u}, /* 17 micro C exploratory */
};
static int verify(const k6_api_t*api,uint8_t reg,uint16_t v){
    return api->fd_write(reg,v)==0 && api->fd_read(reg)==v ? 0 : -1;
}
static int checked_delay(const k6_api_t*api,uint32_t us){
    if(api->key_down())return -4;
    api->delay_us(us);
    return api->key_down() ? -4 : 0;
}
#endif

int k6_main(const k6_api_t*api){
    if(!api||api->abi!=1||api->level<3)return -3;
    if(api->fd_read(0)!=0x4829u)return -6;
#if !TX16H_BENCH_ENABLE
    api->say("tx16h inert: no conducted RF bench enabled");
    return -9;
#else
    int ret=(int)N_STATES,keyed=0,snapshot=0;
    uint16_t old51=0,old52=0,old70=0,old71=0;
    unsigned i;
    if(api->rx_hz()!=TX16H_HZ||api->key_down())return -2;
    if(KM_RSSI_DBM(api->fd_read(0x67))>-90)return -7;
    api->delay_us(50000u);
    if(KM_RSSI_DBM(api->fd_read(0x67))>-90)return -7;
    if(api->tx_on(TX_LEASE_MS)!=0)return -5;
    keyed=1;
    if(api->tx_pa(0)!=0){ret=-12;goto done;}
    old51=api->fd_read(REG_CT_CTRL);
    old52=api->fd_read(REG_CT_THRESH);
    old70=api->fd_read(0x70u);
    old71=api->fd_read(0x71u);
    snapshot=1;
    if(old51!=0){ret=-13;goto done;}
    /* REG07/08 write-only on this physical B-chip in DCS mode:
     * do not erroneously check their scalar readback (it is 0000).
     */
    if(verify(api,REG_CT_CTRL,0)!=0 ||
       api->fd_write(REG_CT_FREQ,DCS_BAUD_WORD)!=0){
        ret=-14;goto done;
    }
    if(checked_delay(api,60000u)!=0){ret=-4;goto done;}
#if TX16H_RF_ENABLE
    if(api->tx_pa(1)!=0){ret=-12;goto done;}
#endif
    if(checked_delay(api,40000u)!=0){ret=-4;goto done;}
    for(i=0;i<N_STATES;i++){
        if(api->fd_write(REG_DCS_DATA,STATES[i].low)!=0 ||
           api->fd_write(REG_DCS_DATA,STATES[i].high)!=0 ||
           verify(api,REG_CT_CTRL,DCS_ON)!=0){
            ret=-14;goto done;
        }
        if(checked_delay(api,STATES[i].dwell_us)!=0){ret=-4;goto done;}
    }
    if(verify(api,REG_CT_CTRL,0)!=0){ret=-14;goto done;}
    if(checked_delay(api,60000u)!=0){ret=-4;goto done;}
done:
    if(keyed){
        (void)api->tx_pa(0);
        if(snapshot){
            if(verify(api,REG_CT_CTRL,0)!=0)ret=-15;
            if(verify(api,REG_CT_THRESH,old52)!=0)ret=-15;
            if(verify(api,0x70u,old70)!=0)ret=-15;
            if(verify(api,0x71u,old71)!=0)ret=-15;
            if(verify(api,REG_CT_CTRL,old51)!=0)ret=-15;
        }
        api->tx_off();
    }
    api->say(ret==(int)N_STATES
        ? "tx16h raw23 bitclock n=18 complete"
        : "tx16h abort; restored TX OFF");
    return ret;
#endif
}
