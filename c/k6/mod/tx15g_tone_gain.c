/* TX-15G: time-vary the internal audio-tone gain while RF stays keyed.
 *
 * One fixed 1091-Hz REG71 oscillator is amplitude-shaped through REG70.
 * This measures an independent audio-FM modulation vector, NOT RF PA AM.
 * Pilot gains are fixed and precede a held-out sequence containing both
 * calibration levels and interpolated levels. REG40 and PA/APC are fixed.
 *
 * Inert unless the guarded bench macros are all explicitly enabled.
 * Conducted 433.500 MHz only; TX lease 1800 ms; no main-MCU flash.
 * SPDX-License-Identifier: MIT
 */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
#ifndef TX15G_BENCH_ENABLE
#define TX15G_BENCH_ENABLE 0
#endif
#ifndef TX15G_RF_ENABLE
#define TX15G_RF_ENABLE 0
#endif
#ifndef TX15G_FIXTURE_ACK
#define TX15G_FIXTURE_ACK 0
#endif
#ifndef TX15G_WATCHDOG_ACK
#define TX15G_WATCHDOG_ACK 0
#endif
#ifndef TX15G_HZ
#define TX15G_HZ 433500000u
#endif
#if TX15G_RF_ENABLE && (!TX15G_BENCH_ENABLE || !TX15G_FIXTURE_ACK || !TX15G_WATCHDOG_ACK)
#error "TX15G RF requires explicit fixture and watchdog acknowledgments"
#endif
#if TX15G_HZ != 433500000u
#error "TX15G only supports the conducted 433.500MHz test fixture"
#endif

#define REG_TONE_GAIN 0x70u
#define REG_TONE_FREQ 0x71u
#define REG_CTCSS_CTRL 0x51u
#define REG_CTCSS_FREQ 0x07u
#define REG_DEVIATION 0x40u
#define TONE_FREQ_WORD 11356u
#define TONE_ENABLE 0x8000u
#define TONE_GAIN_SHIFT 8u
#define N_EVENTS 48u
#ifndef TX15G_EVENT_US
#define TX15G_EVENT_US 25000u
#endif
#define TX_LEASE_MS 1800u

#if TX15G_BENCH_ENABLE
static const uint8_t GAIN[N_EVENTS]={
    /* 16-event randomized calibration pilot with repeated endpoints */
    0,60,8,52,16,44,24,36,32,40,48,0,56,20,60,4,
    /* 32-event held-out vector, not used to fit its mapping */
    0,60,8,52,16,44,24,36,32,40,48,24,16,56,8,32,
    60,0,40,20,48,12,28,52,4,36,20,56,12,44,28,0
};
static int write_verify(const k6_api_t *api,uint8_t reg,uint16_t value){
    return api->fd_write(reg,value)==0 && api->fd_read(reg)==value ? 0:-1;
}
static int wait_checked(const k6_api_t *api,uint32_t us){
    if(api->key_down())return -4;
    api->delay_us(us);
    return api->key_down() ? -4:0;
}
#endif

int k6_main(const k6_api_t *api){
    if(!api||api->abi!=1||api->level<3)return -3;
    if(api->fd_read(0)!=0x4829u)return -6;
#if !TX15G_BENCH_ENABLE
    api->say("tx15g inert: bench mode required");
    return -9;
#else
    unsigned i;
    int ret=N_EVENTS,keyed=0,snapshot=0;
    uint16_t old70=0,old71=0,old51=0,old52=0,old07=0,old40=0;
    if(api->rx_hz()!=TX15G_HZ||api->key_down())return -2;
    if(KM_RSSI_DBM(api->fd_read(0x67))>-90)return -7;
    api->delay_us(50000u);
    if(KM_RSSI_DBM(api->fd_read(0x67))>-90)return -7;
    if(api->tx_on(TX_LEASE_MS)!=0)return -5;
    keyed=1;
    if(api->tx_pa(0)!=0){ret=-12;goto done;}
    old70=api->fd_read(REG_TONE_GAIN);
    old71=api->fd_read(REG_TONE_FREQ);
    old51=api->fd_read(REG_CTCSS_CTRL);
    old52=api->fd_read(0x52u);
    old07=api->fd_read(REG_CTCSS_FREQ);
    old40=api->fd_read(REG_DEVIATION);
    snapshot=1;
    if(old51!=0||old40!=0x3516u){ret=-13;goto done;}
    if(write_verify(api,REG_CTCSS_CTRL,0)!=0||
       write_verify(api,REG_TONE_FREQ,TONE_FREQ_WORD)!=0||
       write_verify(api,REG_TONE_GAIN,TONE_ENABLE)!=0){ret=-14;goto done;}
    if(wait_checked(api,50000u)!=0){ret=-4;goto done;}
#if TX15G_RF_ENABLE
    if(api->tx_pa(1)!=0){ret=-12;goto done;}
#endif
    for(i=0;i<N_EVENTS;i++){
        uint16_t word=GAIN[i] ?
            (uint16_t)(TONE_ENABLE|((uint16_t)GAIN[i]<<TONE_GAIN_SHIFT)) : 0u;
        if(api->key_down()||api->fd_write(REG_TONE_GAIN,word)!=0){ret=-14;goto done;}
        if(wait_checked(api,TX15G_EVENT_US)!=0){ret=-4;goto done;}
    }
    if(api->fd_read(REG_TONE_GAIN)!=(GAIN[N_EVENTS-1] ?
       (uint16_t)(TONE_ENABLE|((uint16_t)GAIN[N_EVENTS-1]<<TONE_GAIN_SHIFT)) : 0u) ||
       api->fd_read(REG_DEVIATION)!=old40){ret=-14;goto done;}
    if(write_verify(api,REG_TONE_GAIN,0)!=0||wait_checked(api,50000u)!=0){ret=-14;goto done;}
done:
    if(keyed){
        (void)api->tx_pa(0);
        if(snapshot){
            if(write_verify(api,REG_TONE_GAIN,0)!=0)ret=-15;
            if(write_verify(api,REG_TONE_FREQ,old71)!=0)ret=-15;
            if(write_verify(api,REG_CTCSS_FREQ,old07)!=0)ret=-15;
            if(write_verify(api,0x52u,old52)!=0)ret=-15;
            if(write_verify(api,REG_CTCSS_CTRL,old51)!=0)ret=-15;
            if(write_verify(api,REG_TONE_GAIN,old70)!=0)ret=-15;
            if(api->fd_read(REG_DEVIATION)!=old40)ret=-15;
        }
        api->tx_off();
    }
    api->say(ret==N_EVENTS?"tx15g 48 tone-gain events complete":"tx15g abort; sources and TX released");
    return ret;
#endif
}
