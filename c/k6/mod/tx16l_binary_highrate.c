/* TX16L: independent stress test of 250/333/500bps source-bit control.
 * Same strict 1800ms conducted PA watchdog as TX16K, no SPI erase.
 * New 40bit messages and fixed source rate correction BEFORE physical RF.
 * May fail above the internal low-rate DCS analog bandwidth.
 */
/* Flux TX16L — prospective multi-rate arbitrary binary-FM payload over
 * raw REG08 all-zero/all-one DCS source words on K6 B-chip.
 *
 * Three distinct 40bit ASCII payloads, no on-air decoder feedback:
 *  SPEED: 40 bits x ~ 4ms = ~250bits/s
 *  K6MOD: 40 bits x ~ 3ms = ~333bits/s
 *  PIXEL: 40 bits x ~ 2ms = ~500bits/s
 * Firmware source delay is reduced by independently measured
 * +0.605ms per-word SPI/readback overhead from old TX16I capture.
 *
 * Source DEFAULT INERT; no RF unless explicit bench/fixture/watchdog
 * and RF compile-time ACKs. Single 1800ms TX lease at 433.500MHz
 * dummy load; no PLL/MICIN/APC/native FSK FIFO writes.
 * Output is binary FM deviation, NOT arbitrary complex RF I/Q.
 * SPDX-License-Identifier: MIT
 */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
#ifndef TX16L_BENCH_ENABLE
#define TX16L_BENCH_ENABLE 0
#endif
#ifndef TX16L_RF_ENABLE
#define TX16L_RF_ENABLE 0
#endif
#ifndef TX16L_FIXTURE_ACK
#define TX16L_FIXTURE_ACK 0
#endif
#ifndef TX16L_WATCHDOG_ACK
#define TX16L_WATCHDOG_ACK 0
#endif
#ifndef TX16L_HZ
#define TX16L_HZ 433500000u
#endif
#if TX16L_RF_ENABLE && (!TX16L_BENCH_ENABLE || !TX16L_FIXTURE_ACK || !TX16L_WATCHDOG_ACK)
#error "TX16L conducted PA-on requires bench, dummy-load and watchdog ACK"
#endif
#if TX16L_HZ != 433500000u
#error "TX16L only supports known 433500000Hz conducted load"
#endif
#define REG_DCS_CLOCK 0x07u
#define REG_DCS_WORD 0x08u
#define REG_DCS_CTRL 0x51u
#define DCS_CTRL_ON 0x8032u
#define TX_WATCHDOG_MS 1800u
#define BITS_PER_SEGMENT 40u
#define N_SEGMENTS 3u

#if TX16L_BENCH_ENABLE
/* MSB first, source literal ASCII:
 *  SPEED  53 50 45 45 44
 *  K6MOD  4b 36 4d 4f 44
 *  PIXEL  50 49 58 45 4c
 */
static const uint8_t MESSAGES[N_SEGMENTS][5]={
    {0x53u,0x50u,0x45u,0x45u,0x44u},
    {0x4bu,0x36u,0x4du,0x4fu,0x44u},
    {0x50u,0x49u,0x58u,0x45u,0x4cu},
};
/* These source delays are 600us shorter than each target wall-clock
 * period because REG08/REG51 writes/readback are not instantaneous.
 * This correction was observed on unrelated TX16I data BEFORE TX16L.
 */
static const uint32_t SOURCE_DELAY_US[N_SEGMENTS]={3400u,2400u,1400u};
static int verify(const k6_api_t*api,uint8_t reg,uint16_t value){
    return api->fd_write(reg,value)==0 &&
           api->fd_read(reg)==value ? 0 : -1;
}
static int waited(const k6_api_t*api,uint32_t us){
    if(api->key_down())return -4;
    api->delay_us(us);
    return api->key_down() ? -4:0;
}
static int transmit_binary(const k6_api_t*api,uint8_t bit){
    uint16_t low=bit ? 0x0fffu:0x0000u;
    uint16_t high=bit ? 0x87ffu:0x8000u;
    if(api->fd_write(REG_DCS_WORD,low)!=0 ||
       api->fd_write(REG_DCS_WORD,high)!=0 ||
       verify(api,REG_DCS_CTRL,DCS_CTRL_ON)!=0)return -14;
    return 0;
}
#endif

int k6_main(const k6_api_t*api){
    if(!api||api->abi!=1||api->level<3)return -3;
    if(api->fd_read(0)!=0x4829u)return -6;
#if !TX16L_BENCH_ENABLE
    api->say("tx16l inert; physical bench disabled");
    return -9;
#else
    uint16_t old51=0,old52=0,old70=0,old71=0;
    int keyed=0,snapshot=0,ret=120;
    unsigned seg,byte,bit;
    if(api->rx_hz()!=TX16L_HZ||api->key_down())return -2;
    if(KM_RSSI_DBM(api->fd_read(0x67))>-90)return -7;
    api->delay_us(50000u);
    if(KM_RSSI_DBM(api->fd_read(0x67))>-90)return -7;
    if(api->tx_on(TX_WATCHDOG_MS)!=0)return -5;
    keyed=1;
    if(api->tx_pa(0)!=0){ret=-12;goto done;}
    old51=api->fd_read(REG_DCS_CTRL);
    old52=api->fd_read(0x52u);
    old70=api->fd_read(0x70u);
    old71=api->fd_read(0x71u);
    snapshot=1;
    if(old51!=0){ret=-13;goto done;}
    /* B-chip REG07/08 read back zero although writes succeed, so do
     * not compare their values as if they were scalar reg mirrors. */
    if(verify(api,REG_DCS_CTRL,0)!=0 ||
       api->fd_write(REG_DCS_CLOCK,0x0ad7u)!=0){ret=-14;goto done;}
    if(waited(api,60000u)!=0){ret=-4;goto done;}
#if TX16L_RF_ENABLE
    if(api->tx_pa(1)!=0){ret=-12;goto done;}
#endif
    if(waited(api,40000u)!=0){ret=-4;goto done;}
    /* First standard pilot source: DCS 023, known bit pattern. */
    if(api->fd_write(REG_DCS_WORD,0x0813u)!=0 ||
       api->fd_write(REG_DCS_WORD,0x8763u)!=0 ||
       verify(api,REG_DCS_CTRL,DCS_CTRL_ON)!=0){ret=-14;goto done;}
    if(waited(api,180000u)!=0){ret=-4;goto done;}
    /* Train FM level threshold only from 1/0/1/0 NONMESSAGE controls. */
    for(bit=0;bit<4u;bit++){
        if(transmit_binary(api,(uint8_t)(bit%2u==0u))!=0){ret=-14;goto done;}
        if(waited(api,85000u)!=0){ret=-4;goto done;}
    }
    for(seg=0;seg<N_SEGMENTS;seg++){
        for(byte=0;byte<5u;byte++){
            for(bit=0;bit<8u;bit++){
                uint8_t value=(uint8_t)((MESSAGES[seg][byte]>>(7u-bit))&1u);
                if(transmit_binary(api,value)!=0){ret=-14;goto done;}
                if(waited(api,SOURCE_DELAY_US[seg])!=0){ret=-4;goto done;}
            }
        }
    }
    if(verify(api,REG_DCS_CTRL,0)!=0){ret=-14;goto done;}
    if(waited(api,60000u)!=0){ret=-4;goto done;}
done:
    if(keyed){
        (void)api->tx_pa(0);
        if(snapshot){
            if(verify(api,REG_DCS_CTRL,0)!=0)ret=-15;
            if(verify(api,0x52u,old52)!=0)ret=-15;
            if(verify(api,0x70u,old70)!=0)ret=-15;
            if(verify(api,0x71u,old71)!=0)ret=-15;
            if(verify(api,REG_DCS_CTRL,old51)!=0)ret=-15;
        }
        api->tx_off();
    }
    api->say(ret==120 ? "tx16l 120bit 250to500 complete"
                     : "tx16l abort; TX OFF");
    return ret;
#endif
}
