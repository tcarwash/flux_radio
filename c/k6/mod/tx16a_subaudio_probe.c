/* TX-16A: FD6818B independent subaudio CTCSS TX dynamic-register probe.
 * Default binary is INERT. PA-on allowed only by an explicit, bounded,
 * hash-pinned dummy-load bench. No normal on-air use or station ID.
 *
 * Hypothesis: while RF is keyed, REG_07 bank 0 (CTC1) updates the FM
 * subaudio tone without TXOFF/RXON. REG_51 enables/disables CTCSS source.
 * This path is separate from the native tone oscillator REG_70/71.
 *
 * Stock B-chip Rust driver fd6818b.rs:
 * REG_CTCSS 0x51, REG_SUBAUDIO_FREQ 0x07,
 * subaudio_reg_word(tenthsHz) = trunc(tenthsHz*206489/100000).
 * Note REG_07 banks: 0x0000..0x1FFF CTC1, 0x2000 tail CTC2.
 *
 * All eight 185-ms regions are fixed and predeclared:
 *  0 off; 1 100 Hz on; 2 67 Hz (07-only); 3 151.4 Hz (07-only);
 *  4 100 Hz (07-only); 5 off; 6 203.5 Hz on; 7 off/guard.
 * The first and last 185-ms regions are negative controls.
 * The PA remains ON while changing CTCSS generator words.
 *
 * SPDX-License-Identifier: MIT
 */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"

#ifndef TX16_BENCH_ENABLE
#define TX16_BENCH_ENABLE 0
#endif
#ifndef TX16_RF_ENABLE
#define TX16_RF_ENABLE 0
#endif
#ifndef TX16_FIXTURE_ACK
#define TX16_FIXTURE_ACK 0
#endif
#ifndef TX16_WATCHDOG_ACK
#define TX16_WATCHDOG_ACK 0
#endif
#ifndef TX16_HZ
#define TX16_HZ 433500000u
#endif
#if TX16_RF_ENABLE && (!TX16_BENCH_ENABLE || !TX16_FIXTURE_ACK || !TX16_WATCHDOG_ACK)
#error "TX16 RF requires enabled bench, confirmed dummy load and watchdog"
#endif
#if TX16_RF_ENABLE && TX16_HZ != 433500000u
#error "TX16 conducted RF frequency locked to 433.500 MHz"
#endif

#define REG_CTCSS 0x51u
#define REG_CT_FREQ 0x07u
#define REG_CT_THRESH 0x52u
#define REG_TONE_GAIN 0x70u
#define REG_TONE_FREQ 0x71u
#define TEST_MS 1800u
#define PREP_US 60000u
#define NUM_STEPS 8u
#define STEP_US 185000u
#define CTCSS_ON (0x9000u | 0x32u)
#define CTCSS_OFF 0u
#define CTCSS_TAIL_WORD 0x21CDu

#if TX16_BENCH_ENABLE
/* These deliberately avoid unsupported 0x30/33/36/37 writes. */
static const uint16_t words[NUM_STEPS] = {
    0u, 2064u, 1383u, 3126u, 2064u, 0u, 4202u, 0u
};
static const uint16_t expected_tenths_hz[NUM_STEPS] = {
    0u, 1000u, 670u, 1514u, 1000u, 0u, 2035u, 0u
};
static void *keep_compiler_honest(void) {return (void *)expected_tenths_hz;}
static int restore_reg(const k6_api_t *api, uint8_t reg, uint16_t prior) {
    if (api->fd_write(reg,prior) != 0) return -1;
    return api->fd_read(reg)==prior ? 0 : -1;
}
#endif

int k6_main(const k6_api_t *api) {
    if (!api || api->abi != 1 || api->level < 3) return -3;
    if (api->fd_read(0) != 0x4829u) return -6;
#if !TX16_BENCH_ENABLE
    api->say("TX16 disabled: bench build required");
    return -9;
#else
    int ret = (int)NUM_STEPS;
    unsigned step, chunk;
    int keyed=0;
    uint16_t prior07=0, prior51=0, prior52=0;
    uint16_t prior70=0, prior71=0;
    (void)keep_compiler_honest();
    if (api->rx_hz() != TX16_HZ) return -2;
    if (api->key_down()) return -4;
    if (KM_RSSI_DBM(api->fd_read(0x67)) > -90) return -7;
    api->delay_us(50000u);
    if (KM_RSSI_DBM(api->fd_read(0x67)) > -90) return -7;

    if (api->tx_on(TEST_MS) != 0) return -5;
    keyed=1;
    if (api->tx_pa(0) != 0) {ret=-12;goto done;}
    prior07=api->fd_read(REG_CT_FREQ);
    prior51=api->fd_read(REG_CTCSS);
    prior52=api->fd_read(REG_CT_THRESH);
    prior70=api->fd_read(REG_TONE_GAIN);
    prior71=api->fd_read(REG_TONE_FREQ);

    /* tx_on normally disables subaudio. Do not inherit an unknown
     * external CTCSS source; refuse rather than stacking unknown audio.
     */
    if (prior51 != 0u) {ret=-13;goto done;}
    if (api->fd_write(REG_CTCSS,CTCSS_OFF) != 0) {ret=-12;goto done;}
    if (api->fd_write(REG_CT_FREQ,CTCSS_TAIL_WORD) != 0) {ret=-12;goto done;}
    api->delay_us(PREP_US);
    if (api->key_down()) {ret=-4;goto done;}
#if TX16_RF_ENABLE
    if (api->tx_pa(1) != 0) {ret=-12;goto done;}
#endif

    for (step=0;step<NUM_STEPS;step++) {
        if (api->key_down()) {ret=-4;break;}
#if !TX16_RF_ENABLE
        if (api->tx_pa(0) < 0) {ret=-12;break;}
#endif
        /* 0/5/7 are deliberate no-subaudio plateaus; 2/3/4
         * update only REG_07 while CTCSS stays enabled.
         * No rekey, PLL word change, MIC or tone oscillator writes.
         */
        if (words[step]==0u) {
            if (api->fd_write(REG_CTCSS,CTCSS_OFF) != 0) {ret=-12;break;}
        } else {
            if (api->fd_write(REG_CT_FREQ,words[step]) != 0) {ret=-12;break;}
            if (step==1u || step==6u) {
                if (api->fd_write(REG_CTCSS,CTCSS_ON) != 0) {ret=-12;break;}
            }
        }
        /* Delay in 5-ms chunks: watchdog serviced by API, physical
         * key interruption honored throughout every plateau. */
        for (chunk=0;chunk<STEP_US/5000u;chunk++) {
            if (api->key_down()) {ret=-4;break;}
            api->delay_us(5000u);
        }
        if (ret!=(int)NUM_STEPS) break;
    }

done:
    if (keyed) {
        (void)api->tx_pa(0);
        /* Restore all modified FD register values before tx_off.
         * State machine owns radio RX init after tx_off. */
        if (restore_reg(api,REG_CTCSS,CTCSS_OFF)!=0) ret=-14;
        if (restore_reg(api,REG_CT_FREQ,prior07)!=0) ret=-14;
        if (restore_reg(api,REG_CT_THRESH,prior52)!=0) ret=-14;
        if (restore_reg(api,REG_TONE_GAIN,prior70)!=0) ret=-14;
        if (restore_reg(api,REG_TONE_FREQ,prior71)!=0) ret=-14;
        if (restore_reg(api,REG_CTCSS,prior51)!=0) ret=-14;
        api->tx_off();
    }
    if (ret==(int)NUM_STEPS)
        api->say("tx16a 8 steps 185ms; CTCSS test complete");
    else api->say("tx16a abort; CTCSS and TX released");
    return ret;
#endif
}
