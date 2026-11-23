/* TX16N: selected 40-bit payload via one-register DCS polarity FM.
 *
 * REG08 remains the all-one DCS word. Each symbol changes only REG51
 * between normal (1) and inverted (0). The 24-symbol alternating preamble
 * uses a configurable requested dwell (default 3050us). TX16M measured
 * ~210us per polarity write/check. The separately frozen v12 wrapper uses
 * 3020us and one trailing stop symbol to probe the repeated 310bps final-bit
 * error without changing the 40-bit EAGER payload or its receiver.
 *
 * Default inert. RF build requires explicit fixture/watchdog ACK macros.
 * Conducted 433.500MHz only; no MCU flash, SPI erase, MICIN, PLL, or FSK.
 * SPDX-License-Identifier: MIT
 */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
#ifndef TX16N_BENCH_ENABLE
#define TX16N_BENCH_ENABLE 0
#endif
#ifndef TX16N_RF_ENABLE
#define TX16N_RF_ENABLE 0
#endif
#ifndef TX16N_FIXTURE_ACK
#define TX16N_FIXTURE_ACK 0
#endif
#ifndef TX16N_WATCHDOG_ACK
#define TX16N_WATCHDOG_ACK 0
#endif
#ifndef TX16N_HZ
#define TX16N_HZ 433500000u
#endif
#if TX16N_RF_ENABLE && (!TX16N_BENCH_ENABLE || !TX16N_FIXTURE_ACK || !TX16N_WATCHDOG_ACK)
#error "TX16N RF requires confirmed fixture and watchdog"
#endif
#if TX16N_HZ != 433500000u
#error "TX16N only accepts the conducted 433.500MHz fixture"
#endif

#define REG_DCS_CLOCK 0x07u
#define REG_DCS_WORD 0x08u
#define REG_DCS_CTRL 0x51u
#define DCS_NORMAL 0x8032u
#define DCS_INVERTED 0xA032u
#define TX_LEASE_MS 1800u
#define PILOT_US 200000u
#define CONTROL_US 240000u
#ifndef TX16N_SYMBOL_US
#define TX16N_SYMBOL_US 3050u
#endif
#ifndef TX16N_POSTAMBLE
#define TX16N_POSTAMBLE 0
#endif
#ifndef TX16N_PAYLOAD_N0CALL
#define TX16N_PAYLOAD_N0CALL 0
#endif
#ifndef TX16N_PAYLOAD_N0CALL73
#define TX16N_PAYLOAD_N0CALL73 0
#endif
#ifndef TX16N_SYNC_TRAIN
#define TX16N_SYNC_TRAIN 0
#endif
#ifndef TX16N_EXTENDED_PREAMBLE
#define TX16N_EXTENDED_PREAMBLE 0
#endif
#if TX16N_EXTENDED_PREAMBLE
#define PREAMBLE_BITS 48u
#else
#define PREAMBLE_BITS 24u
#endif
#if TX16N_PAYLOAD_N0CALL73
#define PAYLOAD_BITS 64u
#elif TX16N_PAYLOAD_N0CALL
#define PAYLOAD_BITS 48u
#else
#define PAYLOAD_BITS 40u
#endif

#if TX16N_BENCH_ENABLE
#if TX16N_PAYLOAD_N0CALL73
static const uint8_t PAYLOAD[PAYLOAD_BITS]={
    0,1,0,0,1,1,1,0, /* N */
    0,0,1,1,0,0,0,0, /* 0 */
    0,1,0,0,0,0,1,1, /* C */
    0,1,0,0,0,0,0,1, /* A */
    0,1,0,0,1,1,0,0, /* L */
    0,1,0,0,1,1,0,0, /* L */
    0,0,1,1,0,1,1,1, /* 7 */
    0,0,1,1,0,0,1,1, /* 3 */
};
#define COMPLETE_MESSAGE "tx16n N0CALL73 64bit polarity payload complete"
#elif TX16N_PAYLOAD_N0CALL
static const uint8_t PAYLOAD[PAYLOAD_BITS]={
    0,1,0,0,1,1,1,0, /* N */
    0,0,1,1,0,0,0,0, /* 0 */
    0,1,0,0,0,0,1,1, /* C */
    0,1,0,0,0,0,0,1, /* A */
    0,1,0,0,1,1,0,0, /* L */
    0,1,0,0,1,1,0,0, /* L */
};
#define COMPLETE_MESSAGE "tx16n N0CALL 48bit polarity payload complete"
#else
static const uint8_t PAYLOAD[PAYLOAD_BITS]={
    0,1,0,0,0,1,0,1, /* E */
    0,1,0,0,0,0,0,1, /* A */
    0,1,0,0,0,1,1,1, /* G */
    0,1,0,0,0,1,0,1, /* E */
    0,1,0,1,0,0,1,0, /* R */
};
#define COMPLETE_MESSAGE "tx16n EAGER 40bit polarity payload complete"
#endif
static int put_verify(const k6_api_t *api,uint8_t reg,uint16_t value){
    return api->fd_write(reg,value)==0 && api->fd_read(reg)==value ? 0:-1;
}
static int wait_checked(const k6_api_t *api,uint32_t us){
    if(api->key_down())return -4;
    api->delay_us(us);
    return api->key_down() ? -4:0;
}
static int symbol(const k6_api_t *api,uint8_t bit,uint32_t dwell){
    uint16_t value=bit ? DCS_NORMAL:DCS_INVERTED;
    if(api->fd_write(REG_DCS_CTRL,value)!=0)return -1;
    return wait_checked(api,dwell);
}
static int raw_word(const k6_api_t *api,uint16_t lo,uint16_t hi){
    return api->fd_write(REG_DCS_WORD,lo)==0 &&
           api->fd_write(REG_DCS_WORD,hi)==0 ? 0:-1;
}
#endif

int k6_main(const k6_api_t *api){
    if(!api||api->abi!=1||api->level<3)return -3;
    if(api->fd_read(0)!=0x4829u)return -6;
#if !TX16N_BENCH_ENABLE
    api->say("tx16n inert: bench mode required");
    return -9;
#else
    static const uint8_t preamble[PREAMBLE_BITS]={
        1,0,1,0,1,0,1,0,1,0,1,0,
        1,0,1,0,1,0,1,0,1,0,1,0,
#if TX16N_EXTENDED_PREAMBLE
        1,0,1,0,1,0,1,0,1,0,1,0,
        1,0,1,0,1,0,1,0,1,0,1,0
#endif
    };
    static const uint8_t controls[4]={1,0,1,0};
    unsigned i;
    int ret=PAYLOAD_BITS,keyed=0,snapshot=0;
    uint16_t old51=0,old52=0,old70=0,old71=0;
    if(api->rx_hz()!=TX16N_HZ||api->key_down())return -2;
    if(KM_RSSI_DBM(api->fd_read(0x67))>-90)return -7;
    api->delay_us(50000u);
    if(KM_RSSI_DBM(api->fd_read(0x67))>-90)return -7;
    if(api->tx_on(TX_LEASE_MS)!=0)return -5;
    keyed=1;
    if(api->tx_pa(0)!=0){ret=-12;goto done;}
    old51=api->fd_read(REG_DCS_CTRL);
    old52=api->fd_read(0x52u);
    old70=api->fd_read(0x70u);
    old71=api->fd_read(0x71u);
    snapshot=1;
    if(old51!=0){ret=-13;goto done;}
    if(put_verify(api,REG_DCS_CTRL,0)!=0 ||
       api->fd_write(REG_DCS_CLOCK,0x0AD7u)!=0 ||
       raw_word(api,0x0FFFu,0x87FFu)!=0){ret=-14;goto done;}
    if(wait_checked(api,60000u)!=0){ret=-4;goto done;}
#if TX16N_RF_ENABLE
    if(api->tx_pa(1)!=0){ret=-12;goto done;}
#endif
    if(wait_checked(api,40000u)!=0){ret=-4;goto done;}
    /* Independent known DCS pilot, excluded from data decisions. */
    if(raw_word(api,0x0813u,0x8763u)!=0 ||
       put_verify(api,REG_DCS_CTRL,DCS_NORMAL)!=0){ret=-14;goto done;}
    if(wait_checked(api,PILOT_US)!=0){ret=-4;goto done;}
    /* The pilot overwrote REG08; restore the intended all-one raw source. */
    if(raw_word(api,0x0FFFu,0x87FFu)!=0){ret=-14;goto done;}
    /* Long 1/0/1/0 source-level controls train threshold only. */
    for(i=0;i<4u;i++){
        if(put_verify(api,REG_DCS_CTRL,controls[i] ? DCS_NORMAL:DCS_INVERTED)!=0){
            ret=-14;goto done;
        }
        if(wait_checked(api,CONTROL_US)!=0){ret=-4;goto done;}
    }
    /* Timing is fitted from this known, held-out 24-symbol preamble. */
    for(i=0;i<PREAMBLE_BITS;i++){
        if(symbol(api,preamble[i],TX16N_SYMBOL_US)!=0){ret=-14;goto done;}
    }
#if TX16N_SYNC_TRAIN
    /* Known timing-only marker immediately before the held-out payload. */
    {
        static const uint8_t sync[16]={1,1,0,1,0,1,0,1,1,0,0,1,0,0,1,0};
        for(i=0;i<16u;i++){
            if(symbol(api,sync[i],TX16N_SYMBOL_US)!=0){ret=-14;goto done;}
        }
    }
#endif
    /* The chosen payload gets no per-symbol readback or receiver tuning. */
    for(i=0;i<PAYLOAD_BITS;i++){
        if(symbol(api,PAYLOAD[i],TX16N_SYMBOL_US)!=0){ret=-14;goto done;}
    }
    if(api->fd_read(REG_DCS_CTRL)!=(PAYLOAD[PAYLOAD_BITS-1] ? DCS_NORMAL:DCS_INVERTED)){
        ret=-14;goto done;
    }
#if TX16N_POSTAMBLE
    /* Keep the PA keyed for one known stop symbol after the held-out payload. */
    if(symbol(api,1u,TX16N_SYMBOL_US)!=0){ret=-14;goto done;}
#endif
    if(put_verify(api,REG_DCS_CTRL,0)!=0){ret=-14;goto done;}
    if(wait_checked(api,60000u)!=0){ret=-4;goto done;}
done:
    if(keyed){
        (void)api->tx_pa(0);
        if(snapshot){
            if(put_verify(api,REG_DCS_CTRL,0)!=0)ret=-15;
            /* REG07/08 are banked; TXOFF/core RX setup restores them. */
            if(put_verify(api,0x52u,old52)!=0)ret=-15;
            if(put_verify(api,0x70u,old70)!=0)ret=-15;
            if(put_verify(api,0x71u,old71)!=0)ret=-15;
            if(put_verify(api,REG_DCS_CTRL,old51)!=0)ret=-15;
        }
        api->tx_off();
    }
    api->say(ret==PAYLOAD_BITS ? COMPLETE_MESSAGE :
                                 "tx16n abort; DCS TX released");
    return ret;
#endif
}
