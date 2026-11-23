/* TX16E v2: FD6818B/BK4829 DCS generator live codeword/polarity switching.
 * The first v1 source was intentionally preserved with its aborted RF trial.
 * A PA-off hardware diagnostic proved REG07 and REG08 accept writes but
 * read as zero: they are NOT scalar readback mirrors on this K6.
 * REG51 remains scalar-readable (physical 0x8032 readback).
 * V2 no longer requires REG07 readback and does not use it to invent
 * an original value: core TXOFF -> RX init owns the banked register state.
 * Use real 23-bit Golay(23,12) codewords from stock B-chip Rust driver:
 *  DCS 023: 0x763813 -> REG08 low 0x0813, high 0x8763
 *  DCS 025: 0x6B7815 -> REG08 low 0x0815, high 0x86B7
 * REG07 = 0x0AD7 (134.4-baud DCS clock), REG51 = 0x8032
 * normal or 0xA032 inverted; both under SAME keyed TX.
 *
 * Timeline after PA-on: DCS off 60ms,
 * 023 normal 350ms, 025 normal 350ms,
 * 023 inverted 350ms, 025 inverted 350ms, DCS off 60ms.
 * One 1800-ms lease; dummy-loaded 433.500-MHz fixture only.
 * Default inert; RF requires bench/load/watchdog macro ACK.
 * The internal REG08 low/high latched halves cannot be separately
 * read back as a normal scalar register; disable DCS and return TXOFF
 * to let radio RX initialization own subsequent subaudio setup.
 * SPDX-License-Identifier: MIT
 */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
#ifndef TX16E_BENCH_ENABLE
#define TX16E_BENCH_ENABLE 0
#endif
#ifndef TX16E_RF_ENABLE
#define TX16E_RF_ENABLE 0
#endif
#ifndef TX16E_FIXTURE_ACK
#define TX16E_FIXTURE_ACK 0
#endif
#ifndef TX16E_WATCHDOG_ACK
#define TX16E_WATCHDOG_ACK 0
#endif
#ifndef TX16E_HZ
#define TX16E_HZ 433500000u
#endif
#if TX16E_RF_ENABLE && (!TX16E_BENCH_ENABLE || !TX16E_FIXTURE_ACK || !TX16E_WATCHDOG_ACK)
#error "TX16E RF requires approved guarded conducted dummy-load bench"
#endif
#if TX16E_HZ != 433500000u
#error "TX16E restricts all TX to 433.500-MHz dummy-loaded fixture"
#endif
#define REG_CT_FREQ 0x07u
#define REG_DCS_DATA 0x08u
#define REG_CT_CTRL 0x51u
#define REG_CT_THRESH 0x52u
#define LEASE_MS 1800u
#define DCS_BAUD_WORD 0x0AD7u
#define INTRO_OFF_US 60000u
#define STATE_US 350000u
#define END_OFF_US 60000u
#define SETTLE_US 60000u
#define NSTATES 4u

#if TX16E_BENCH_ENABLE
typedef struct {uint16_t low,high,control;} dcs_step_t;
static const dcs_step_t STEPS[NSTATES]={
  {0x0813u,0x8763u,0x8032u}, /* standard DCS 023 normal */
  {0x0815u,0x86B7u,0x8032u}, /* standard DCS 025 normal */
  {0x0813u,0x8763u,0xA032u}, /* standard DCS 023 inverted */
  {0x0815u,0x86B7u,0xA032u}, /* standard DCS 025 inverted */
};
static int put_verify(const k6_api_t *api,uint8_t reg,uint16_t value) {
    return api->fd_write(reg,value)==0 && api->fd_read(reg)==value ? 0:-1;
}
static int waited(const k6_api_t *api,uint32_t us) {
    if(api->key_down()) return -4;
    api->delay_us(us);
    return api->key_down() ? -4:0;
}
#endif

int k6_main(const k6_api_t *api){
    if(!api || api->abi!=1 || api->level<3)return -3;
    if(api->fd_read(0)!=0x4829u)return -6;
#if !TX16E_BENCH_ENABLE
    api->say("tx16e disabled; bench required");
    return -9;
#else
    unsigned i;
    int ret=(int)NSTATES,keyed=0,snapshot=0;
    uint16_t old51=0,old52=0,old70=0,old71=0;
    if(api->rx_hz()!=TX16E_HZ || api->key_down())return -2;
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
       api->fd_write(REG_CT_FREQ,DCS_BAUD_WORD)!=0){
        ret=-14;goto done;
    }
    if(waited(api,SETTLE_US)!=0){ret=-4;goto done;}
#if TX16E_RF_ENABLE
    if(api->tx_pa(1)!=0){ret=-12;goto done;}
#endif
    if(waited(api,INTRO_OFF_US)!=0){ret=-4;goto done;}
    for(i=0;i<NSTATES;i++){
        /* The two REG08 halfword writes must happen in this exact
         * order. Readback of 08 is *not* proof of a transmitted
         * 23-bit serial code; that's why we record SDR IQ.
         */
        if(api->fd_write(REG_DCS_DATA,STEPS[i].low)!=0 ||
           api->fd_write(REG_DCS_DATA,STEPS[i].high)!=0 ||
           put_verify(api,REG_CT_CTRL,STEPS[i].control)!=0){
            ret=-14;goto done;
        }
        if(waited(api,STATE_US)!=0){ret=-4;goto done;}
    }
    if(put_verify(api,REG_CT_CTRL,0)!=0){ret=-14;goto done;}
    if(waited(api,END_OFF_US)!=0){ret=-4;goto done;}
done:
    if(keyed){
        (void)api->tx_pa(0);
        if(snapshot){
            if(put_verify(api,REG_CT_CTRL,0)!=0)ret=-15;
            /* REG07 (and REG08) readback is zero on the physical B-chip.
             * It is a banked serial generator setting, NOT a scalar
             * readback: TXOFF + the core's RX initialization restore it. */
            if(put_verify(api,REG_CT_THRESH,old52)!=0)ret=-15;
            if(put_verify(api,0x70u,old70)!=0)ret=-15;
            if(put_verify(api,0x71u,old71)!=0)ret=-15;
            if(put_verify(api,REG_CT_CTRL,old51)!=0)ret=-15;
        }
        api->tx_off();
    }
    if(ret==(int)NSTATES)
        api->say("tx16e 4 DCS code/polarity states complete");
    else api->say("tx16e abort; DCS TX disabled");
    return ret;
#endif
}
