/* Prospective TX16J independent 40-bit message, corrective scheduler.
 * Prior TX16I RF showed 20.605ms effective dwell with delay_us(20000),
 * inferred from 23 independent RF transition edges across the first
 * recording, RMS edge-fit 0.081ms. Precommitted TX16J uses delay_us(19400)
 * and NEW message RADIO instead of FLUX!.
 * The receiver keeps nominal 20ms symbol timing and control-only
 * two-level calibration; no payload-dependent phase/time fitting.
 */
/* Flux TX16J: encode literal 40 chosen payload bits "RADIO" in actual
 * RF using two 23-bit DCS source words with all bits 0 or 1.
 * This tests user-selected binary FM symbols, independent of
 * DCS 134.4bps cyclic bit phase. REG08 is written twice per symbol.
 *
 * CONTROL: standard DCS023 pilot 200ms, 1/0/1/0 at 95ms each.
 * MESSAGE: 40 bits MSB-first, effective ~20ms each = ~50 payload bits/s.
 * Continuous PA on ~1480ms under 1800ms firmware TX watchdog.
 * It is *NOT* a sample-accurate arbitrary RF-I/Q DAC.
 *
 * Entire experiment inert by default; all 4 safety macro ACK required
 * for PA-on. User-confirmed dummy load 433500000Hz only.
 * SPDX-License-Identifier: MIT
 */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
#ifndef TX16J_BENCH_ENABLE
#define TX16J_BENCH_ENABLE 0
#endif
#ifndef TX16J_RF_ENABLE
#define TX16J_RF_ENABLE 0
#endif
#ifndef TX16J_FIXTURE_ACK
#define TX16J_FIXTURE_ACK 0
#endif
#ifndef TX16J_WATCHDOG_ACK
#define TX16J_WATCHDOG_ACK 0
#endif
#ifndef TX16J_HZ
#define TX16J_HZ 433500000u
#endif
#if TX16J_RF_ENABLE && (!TX16J_BENCH_ENABLE || !TX16J_FIXTURE_ACK || !TX16J_WATCHDOG_ACK)
#error "TX16J requires confirmed dummy load and watchdog"
#endif
#if TX16J_HZ != 433500000u
#error "TX16J only accepts the conducted dummy-load 433500000Hz fixture"
#endif

#define REG_CT_FREQ 0x07u
#define REG_DCS_DATA 0x08u
#define REG_CT_CTRL 0x51u
#define REG_CT_THRESH 0x52u
#define CT_ON 0x8032u
#define CT_BAUD 0x0AD7u
#define LEASE_MS 1800u
#define PAYLOAD_BITS 40u
#define PAYLOAD_DWELL_US 19400u
#define CTRL_DWELL_US 95000u
#define PILOT_DWELL_US 200000u

#if TX16J_BENCH_ENABLE
/* RADIO ASCII, five bytes, MSB-first: 0x52 0x41 0x44 0x49 0x4F.
 * Every symbol is independently selected from the explicit payload. */
static const uint8_t PAYLOAD[PAYLOAD_BITS]={
0,1,0,1,0,0,1,0,
0,1,0,0,0,0,0,1,
0,1,0,0,0,1,0,0,
0,1,0,0,1,0,0,1,
0,1,0,0,1,1,1,1
};
static int put_verify(const k6_api_t *api,uint8_t reg,uint16_t value){
    return api->fd_write(reg,value)==0 &&
           api->fd_read(reg)==value ? 0 : -1;
}
static int checked_delay(const k6_api_t *api,uint32_t us){
    if(api->key_down())return -4;
    api->delay_us(us);
    return api->key_down() ? -4 : 0;
}
static int bit_word(const k6_api_t *api,uint8_t bit){
    /* DCS 23bit serializer stores all 1s or all 0s.
     * The second REG08 write has bit15 = 'high-half' flag.
     * Return -14 on API refusal, not uncheckable readback.
     */
    const uint16_t low=bit ? 0x0fffu:0u;
    const uint16_t high=bit ? 0x87ffu:0x8000u;
    if(api->fd_write(REG_DCS_DATA,low)!=0 ||
       api->fd_write(REG_DCS_DATA,high)!=0 ||
       put_verify(api,REG_CT_CTRL,CT_ON)!=0)return -14;
    return 0;
}
#endif

int k6_main(const k6_api_t *api){
    if(!api||api->abi!=1||api->level<3)return -3;
    if(api->fd_read(0)!=0x4829u)return -6;
#if !TX16J_BENCH_ENABLE
    api->say("tx16j inert: no RF fixture");
    return -9;
#else
    int ret=40,keyed=0,snapshot=0;
    uint16_t old51=0,old52=0,old70=0,old71=0;
    unsigned i;
    if(api->rx_hz()!=TX16J_HZ||api->key_down())return -2;
    if(KM_RSSI_DBM(api->fd_read(0x67))>-90)return -7;
    api->delay_us(50000u);
    if(KM_RSSI_DBM(api->fd_read(0x67))>-90)return -7;
    if(api->tx_on(LEASE_MS)!=0)return -5;
    keyed=1;
    if(api->tx_pa(0)!=0){ret=-12;goto done;}
    old51=api->fd_read(REG_CT_CTRL);
    old52=api->fd_read(REG_CT_THRESH);
    old70=api->fd_read(0x70u);
    old71=api->fd_read(0x71u);
    snapshot=1;
    if(old51!=0){ret=-13;goto done;}
    if(put_verify(api,REG_CT_CTRL,0)!=0 ||
       api->fd_write(REG_CT_FREQ,CT_BAUD)!=0){
        ret=-14;goto done;
    }
    if(checked_delay(api,60000u)!=0){ret=-4;goto done;}
#if TX16J_RF_ENABLE
    if(api->tx_pa(1)!=0){ret=-12;goto done;}
#endif
    if(checked_delay(api,40000u)!=0){ret=-4;goto done;}
    /* Standard DCS023 pilot validates the source before raw-NRZ. */
    if(api->fd_write(REG_DCS_DATA,0x0813u)!=0 ||
       api->fd_write(REG_DCS_DATA,0x8763u)!=0 ||
       put_verify(api,REG_CT_CTRL,CT_ON)!=0){
       ret=-14;goto done;
    }
    if(checked_delay(api,PILOT_DWELL_US)!=0){ret=-4;goto done;}
    /* Four independent 95ms calibrated levels, known 1,0,1,0.
     * No payload information is used to train the receiver.
     */
    for(i=0;i<4u;i++){
        if(bit_word(api,(uint8_t)(i%2u==0u))!=0){ret=-14;goto done;}
        if(checked_delay(api,CTRL_DWELL_US)!=0){ret=-4;goto done;}
    }
    for(i=0;i<PAYLOAD_BITS;i++){
        if(bit_word(api,PAYLOAD[i])!=0){ret=-14;goto done;}
        if(checked_delay(api,PAYLOAD_DWELL_US)!=0){ret=-4;goto done;}
    }
    if(put_verify(api,REG_CT_CTRL,0)!=0){ret=-14;goto done;}
    if(checked_delay(api,60000u)!=0){ret=-4;goto done;}
done:
    if(keyed){
        (void)api->tx_pa(0);
        if(snapshot){
            if(put_verify(api,REG_CT_CTRL,0)!=0)ret=-15;
            if(put_verify(api,REG_CT_THRESH,old52)!=0)ret=-15;
            if(put_verify(api,0x70u,old70)!=0)ret=-15;
            if(put_verify(api,0x71u,old71)!=0)ret=-15;
            if(put_verify(api,REG_CT_CTRL,old51)!=0)ret=-15;
        }
        api->tx_off();
    }
    api->say(ret==40 ? "tx16j RADIO 40bit NRZ module complete"
                     : "tx16j abort; TX OFF");
    return ret;
#endif
}
