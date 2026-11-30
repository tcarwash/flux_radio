/* TX-29 (EXP-A) FD6818B open-loop PA-bias envelope & CW edge probe.
 *
 * OFFLINE / RADIO-INERT BY DEFAULT (TX29_BENCH_ENABLE=0 -> returns -9).
 * Exercises the stock API level-3 accessible open-loop PA bias DAC
 * REG_19[3:0] (pabias_out: 1.3V..2.8V in 0.1V steps, preserving [15:4])
 * without modifying closed-loop APC target REG_36[15:8] (which exhibits
 * ~90-95 Hz relaxation oscillation at intermediate codes).
 *
 * Four bounded segments inside one <=1800 ms dummy-load TX lease (~920 ms):
 *   E0 (120 ms): baseline carrier (60 ms) + hard tx_pa(0) gap (30 ms) + rise (30 ms)
 *   E1 (330 ms): 10-step REG_19[3:0] ladder {1,0,2,4,6,8,10,12,14,15} + baseline
 *   E2 (240 ms): fast alternating 0/15 square wave at 50 Hz, 200 Hz, and 500 Hz
 *   E3 (180 ms): 3 CW dahs (40 ms mark / 20 ms gap): hard cut, 5 ms linear ramp,
 *                and 5 ms raised-cosine ramp on REG_19[3:0] before tx_pa(0)
 *
 * SPDX-License-Identifier: MIT
 */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"

#ifndef TX29_BENCH_ENABLE
#define TX29_BENCH_ENABLE 0
#endif
#ifndef TX29_RF_ENABLE
#define TX29_RF_ENABLE 0
#endif
#ifndef TX29_FIXTURE_ACK
#define TX29_FIXTURE_ACK 0
#endif
#ifndef TX29_WATCHDOG_ACK
#define TX29_WATCHDOG_ACK 0
#endif
#ifndef TX29_HZ
#define TX29_HZ 433500000u
#endif

#if TX29_RF_ENABLE && (!TX29_BENCH_ENABLE || !TX29_FIXTURE_ACK || !TX29_WATCHDOG_ACK)
#error "TX29 RF requires TX29_BENCH_ENABLE, TX29_FIXTURE_ACK, and TX29_WATCHDOG_ACK"
#endif
#if TX29_HZ != 433500000u
#error "TX29 probe is restricted to the 433.500-MHz dummy-load fixture"
#endif

#define RCC_APB2ENR 0x40021018u
#define TIM17       0x40014800u
#define TIM17_CR1   (TIM17 + 0x00u)
#define TIM17_CNT   (TIM17 + 0x24u)
#define TIM17_PSC   (TIM17 + 0x28u)
#define TIM17_ARR   (TIM17 + 0x2Cu)
#define TIM17_EGR   (TIM17 + 0x14u)
#define TIM17EN     (1u << 18)

#define R_CHIP   0x00u
#define R_PABIAS 0x19u
#define R_STATE  0x30u
#define R_RSSI   0x67u

#define LEASE_MS 1800u

#if TX29_BENCH_ENABLE

static const uint8_t E1_CODES[11] = {
    1u, 0u, 2u, 4u, 6u, 8u, 10u, 12u, 14u, 15u, 1u
};
static const uint8_t RAMP_LIN[8] = { 15u, 13u, 11u, 9u, 7u, 5u, 3u, 0u };
static const uint8_t RAMP_COS[8] = { 15u, 14u, 12u, 9u, 6u, 3u, 1u, 0u };

static inline uint32_t r32(uint32_t a) { return *(volatile uint32_t *)(uintptr_t)a; }
static inline void w32(uint32_t a, uint32_t v) { *(volatile uint32_t *)(uintptr_t)a = v; }

static int safe(const k6_api_t *api) {
    return !api->key_down() && !km_power_switch_off();
}

static char *put_s(char *p, const char *s) {
    while (*s) *p++ = *s++;
    return p;
}

static char *put_hex4(char *p, uint16_t v) {
    static const char h[] = "0123456789ABCDEF";
    int s;
    for (s = 12; s >= 0; s -= 4) *p++ = h[(v >> s) & 0xFu];
    return p;
}

static char *put_u32(char *p, uint32_t v) {
    static const uint32_t pw[] = { 100000u, 10000u, 1000u, 100u, 10u, 1u };
    unsigned i;
    int started = 0;
    for (i = 0; i < 6u; i++) {
        uint32_t d = 0;
        while (v >= pw[i]) { v -= pw[i]; d++; }
        if (d || started || i == 5u) { *p++ = (char)('0' + d); started = 1; }
    }
    return p;
}

/* Wait `us` microseconds in <=2 ms chunks so key/power-off aborts stay crisp. */
static int wait_us_safe(const k6_api_t *api, uint32_t us) {
    while (us > 0u) {
        uint32_t chunk = us > 2000u ? 2000u : us;
        if (!safe(api)) return -4;
        api->delay_us(chunk);
        us -= chunk;
    }
    return 0;
}

/* Write REG_19[3:0] preserving [15:4] and verify exact readback. */
static int write_bias(const k6_api_t *api, uint16_t base19, uint8_t code, uint32_t *wr_count) {
    uint16_t target = (uint16_t)((base19 & 0xFFF0u) | (uint16_t)(code & 0x0Fu));
    if (api->fd_write(R_PABIAS, target) != 0) return -11;
    if (api->fd_read(R_PABIAS) != target) return -12;
    (*wr_count)++;
    return 0;
}

#endif /* TX29_BENCH_ENABLE */

int k6_main(const k6_api_t *api) {
    if (!api || api->abi != 1u || api->level < 3u) return -3;
#if !TX29_BENCH_ENABLE
    api->say("tx29 inert; enable TX29_BENCH_ENABLE");
    return -9;
#else
    uint32_t rcc_save = 0, cr1_save = 0, psc_save = 0, arr_save = 0;
    uint32_t wr_count = 0;
    uint16_t orig19 = 0, base19 = 0;
    int keyed = 0, tim_on = 0, ret = 0;
    unsigned i, k;

    if (api->fd_read(R_CHIP) != 0x4829u) return -6;
    if (api->rx_hz() != TX29_HZ || !safe(api) || (api->fd_read(R_STATE) & 2u)) return -2;
    if (KM_RSSI_DBM(api->fd_read(R_RSSI)) > -90) return -7;
    if (wait_us_safe(api, 50000u) != 0) return -4;
    if (KM_RSSI_DBM(api->fd_read(R_RSSI)) > -90) return -7;

    orig19 = api->fd_read(R_PABIAS);
    base19 = (uint16_t)(orig19 & 0xFFF0u);

    /* Enable TIM17 free-running at 96 MHz for timestamp/latency telemetry. */
    rcc_save = r32(RCC_APB2ENR);
    w32(RCC_APB2ENR, rcc_save | TIM17EN);
    cr1_save = r32(TIM17_CR1);
    psc_save = r32(TIM17_PSC);
    arr_save = r32(TIM17_ARR);
    w32(TIM17_CR1, 0u);
    w32(TIM17_PSC, 0u);
    w32(TIM17_ARR, 0xFFFFu);
    w32(TIM17_EGR, 1u);
    w32(TIM17_CR1, 1u);
    tim_on = 1;

    if (api->tx_on(LEASE_MS) != 0) { ret = -5; goto cleanup; }
    keyed = 1;
    if (api->tx_pa(TX29_RF_ENABLE ? 1 : 0) != 0) { ret = -10; goto cleanup; }

    /* E0: 60 ms baseline carrier, 30 ms hard PA-off, 30 ms PA-on. */
    if ((ret = wait_us_safe(api, 60000u)) != 0) goto cleanup;
    if (api->tx_pa(0) != 0) { ret = -10; goto cleanup; }
    if ((ret = wait_us_safe(api, 30000u)) != 0) goto cleanup;
    if (api->tx_pa(TX29_RF_ENABLE ? 1 : 0) != 0) { ret = -10; goto cleanup; }
    if ((ret = wait_us_safe(api, 30000u)) != 0) goto cleanup;

    /* E1: 11-step open-loop REG_19[3:0] ladder (30 ms/step = 330 ms). */
    for (i = 0; i < 11u; i++) {
        if (!safe(api)) { ret = -4; goto cleanup; }
        if ((ret = write_bias(api, base19, E1_CODES[i], &wr_count)) != 0) goto cleanup;
        if ((ret = wait_us_safe(api, 30000u)) != 0) goto cleanup;
    }

    /* E2: Fast open-loop bandwidth bursts (0 vs 15) at 50, 200, 500 Hz (80 ms each). */
    {
        static const uint16_t HALF_US[3] = { 10000u, 2500u, 1000u };
        static const uint8_t HALF_N[3]   = { 8u, 32u, 80u };
        for (k = 0; k < 3u; k++) {
            for (i = 0; i < HALF_N[k]; i++) {
                uint8_t code = (i & 1u) ? 0u : 15u;
                if (!safe(api)) { ret = -4; goto cleanup; }
                if ((ret = write_bias(api, base19, code, &wr_count)) != 0) goto cleanup;
                if ((ret = wait_us_safe(api, HALF_US[k])) != 0) goto cleanup;
            }
        }
    }

    /* E3: 3 CW dahs (40 ms mark / 20 ms gap): hard, 5 ms linear, 5 ms raised-cosine. */
    for (k = 0; k < 3u; k++) {
        if ((ret = write_bias(api, base19, 15u, &wr_count)) != 0) goto cleanup;
        if (api->tx_pa(TX29_RF_ENABLE ? 1 : 0) != 0) { ret = -10; goto cleanup; }
        if (k == 0u) {
            if ((ret = wait_us_safe(api, 40000u)) != 0) goto cleanup;
            if (api->tx_pa(0) != 0) { ret = -10; goto cleanup; }
        } else {
            const uint8_t *tbl = (k == 1u) ? RAMP_LIN : RAMP_COS;
            if ((ret = wait_us_safe(api, 35000u)) != 0) goto cleanup;
            for (i = 0; i < 8u; i++) {
                if (!safe(api)) { ret = -4; goto cleanup; }
                if ((ret = write_bias(api, base19, tbl[i], &wr_count)) != 0) goto cleanup;
                if ((ret = wait_us_safe(api, 625u)) != 0) goto cleanup;
            }
            if (api->tx_pa(0) != 0) { ret = -10; goto cleanup; }
        }
        if ((ret = wait_us_safe(api, 20000u)) != 0) goto cleanup;
    }

    ret = (int)wr_count;

cleanup:
    if (keyed) {
        (void)api->fd_write(R_PABIAS, orig19);
        (void)api->tx_pa(0);
        api->tx_off();
    }
    if (tim_on) {
        w32(TIM17_CR1, 0u);
        w32(TIM17_PSC, psc_save);
        w32(TIM17_ARR, arr_save);
        w32(TIM17_EGR, 1u);
        w32(TIM17_CR1, cr1_save);
        w32(RCC_APB2ENR, rcc_save);
    }
    if (ret >= 0) {
        char buf[60];
        char *p = buf;
        p = put_s(p, "tx29 ok orig=");
        p = put_hex4(p, orig19);
        p = put_s(p, " wr=");
        p = put_u32(p, wr_count);
        p = put_s(p, " rf=");
        p = put_u32(p, (uint32_t)TX29_RF_ENABLE);
        *p = 0;
        api->say(buf);
    }
    return ret;
#endif
}
