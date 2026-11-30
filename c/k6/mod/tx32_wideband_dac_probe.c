/* TX-32 (EXP-B) FD6818B Wideband Signed DC Frequency DAC probe.
 *
 * OFFLINE / RADIO-INERT BY DEFAULT (TX32_BENCH_ENABLE=0 -> returns -9).
 * Uses stock API level-3 registers only (no MOD_NO_WRITE registers):
 *   - Preloads 64 words of 0xFFFF into native FSK FIFO REG_5F at 1200 baud
 *     (1024 bits = 853 ms continuous DC +1 on the wideband FSK path, short
 *     REG_59=0x0000 1B preamble + 2B sync 0xFFFF).
 *   - B0 (120 ms): Wideband DC droop check (early vs. late offset at REG_70=64).
 *   - B1 (100 ms): REG_59<9> (0x0200) live TX polarity invert discriminator
 *                  (5 x 20 ms slots: +1, -1, +1, -1, +1).
 *   - B2 (160 ms): Differential static-negative bias (REG_08=0x7FFFFF +
 *                  REG_51 inverted gain 48 = -D) + single-write REG_70[6:0]
 *                  8-level signed sweep {0,16,32,48,64,80,96,112} (-D..+D).
 *   - B3 (320 ms): Differential signed DAC 8-FSK frame (16-sym pilot + 40-sym
 *                  CRC-16 held-out payload "FLUX-TX32-DAC" @ 250 sym/s = 224 ms)
 *                  + 32-step linear up-chirp (64 ms) + REG_40 zoom step (32 ms).
 *
 * SPDX-License-Identifier: MIT
 */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"

#ifndef TX32_BENCH_ENABLE
#define TX32_BENCH_ENABLE 0
#endif
#ifndef TX32_RF_ENABLE
#define TX32_RF_ENABLE 0
#endif
#ifndef TX32_FIXTURE_ACK
#define TX32_FIXTURE_ACK 0
#endif
#ifndef TX32_WATCHDOG_ACK
#define TX32_WATCHDOG_ACK 0
#endif
#ifndef TX32_HZ
#define TX32_HZ 433500000u
#endif

#if TX32_RF_ENABLE && (!TX32_BENCH_ENABLE || !TX32_FIXTURE_ACK || !TX32_WATCHDOG_ACK)
#error "TX32 RF requires TX32_BENCH_ENABLE, TX32_FIXTURE_ACK, and TX32_WATCHDOG_ACK"
#endif
#if TX32_HZ != 433500000u
#error "TX32 probe is restricted to the 433.500-MHz dummy-load fixture"
#endif

#define RCC_APB2ENR 0x40021018u
#define TIM17       0x40014800u
#define TIM17_CR1   (TIM17 + 0x00u)
#define TIM17_PSC   (TIM17 + 0x28u)
#define TIM17_ARR   (TIM17 + 0x2Cu)
#define TIM17_EGR   (TIM17 + 0x14u)
#define TIM17EN     (1u << 18)

#define R_CHIP     0x00u
#define R_IRQ      0x02u
#define R_SUBFREQ  0x07u
#define R_DCSDATA  0x08u
#define R_SUBGAIN2 0x2Eu
#define R_STATE    0x30u
#define R_WORK     0x3Fu
#define R_DEV      0x40u
#define R_SUBAUDIO 0x51u
#define R_PREAMBLE 0x58u
#define R_CTRL     0x59u
#define R_SYNC0    0x5Au
#define R_SYNC1    0x5Bu
#define R_SYNC2    0x5Cu
#define R_LENGTH   0x5Du
#define R_FIFO     0x5Fu
#define R_RSSI     0x67u
#define R_GAIN     0x70u
#define R_BAUD     0x72u

#define FSK_MODE_RAW   0x00C1u /* raw FSK 1.2K/2.4K TX, FSK enable */
#define FSK_BAUD_1200  0x3065u /* 1200 baud: 64 words = 1024 bits = 853.3 ms */
#define CTRL_BASE      0x0000u /* 1-byte preamble + 2-byte sync (24 bits = 20 ms) */
#define CTRL_CLR_TX    0x8000u
#define CTRL_TX_EN     0x0800u
#define CTRL_TX_INV    0x0200u /* REG_59<9>: Invert FSK Data (TX mode) */
#define LEN_128B       0x7F00u /* (128 - 1) << 8 */
#define DCS_CLK_134    0x0AD7u
#define SUB_NEG_BIAS   (0xA000u | 48u) /* enable=1, inv=1, dcs=0, gain=48 */
#define G70(g)         ((uint16_t)(0x0080u | ((g) & 0x7Fu)))
#define LEASE_MS       1800u

#if TX32_BENCH_ENABLE

static const uint8_t SAVE_REGS[] = {
    R_WORK, R_CTRL, R_PREAMBLE, R_GAIN, R_BAUD,
    R_SYNC0, R_SYNC1, R_SYNC2, R_LENGTH,
    R_SUBAUDIO, R_SUBFREQ, R_SUBGAIN2, R_DEV
};
#define N_SAVE (sizeof(SAVE_REGS) / sizeof(SAVE_REGS[0]))

static const uint8_t B2_LEVELS[8] = { 0u, 16u, 32u, 48u, 64u, 80u, 96u, 112u };
static const uint8_t M8_GAINS[8]  = { 8u, 24u, 40u, 56u, 72u, 88u, 104u, 120u };
static const uint8_t PILOT_SYM[16] = {
    0u, 7u, 1u, 6u, 2u, 5u, 3u, 4u,
    0u, 7u, 1u, 6u, 2u, 5u, 3u, 4u
};
static const uint8_t PAYLOAD_MSG[13] = {
    'F','L','U','X','-','T','X','3','2','-','D','A','C'
};

static inline uint32_t r32(uint32_t a) { return *(volatile uint32_t *)(uintptr_t)a; }
static inline void w32(uint32_t a, uint32_t v) { *(volatile uint32_t *)(uintptr_t)a = v; }

static int safe(const k6_api_t *api) {
    return !api->key_down() && !km_power_switch_off();
}

static int wait_us_safe(const k6_api_t *api, uint32_t us) {
    while (us > 0u) {
        uint32_t chunk = us > 2000u ? 2000u : us;
        if (!safe(api)) return -4;
        api->delay_us(chunk);
        us -= chunk;
    }
    return 0;
}

static uint16_t crc16_ccitt(const uint8_t *p, unsigned n) {
    uint16_t c = 0xFFFFu;
    unsigned i, b;
    for (i = 0; i < n; i++) {
        c ^= (uint16_t)((uint16_t)p[i] << 8);
        for (b = 0; b < 8u; b++) {
            c = (c & 0x8000u) ? (uint16_t)((c << 1) ^ 0x1021u) : (uint16_t)(c << 1);
        }
    }
    return c;
}

static char *put_s(char *p, const char *s) {
    while (*s) *p++ = *s++;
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

static int wr_reg(const k6_api_t *api, uint8_t reg, uint16_t val) {
    return api->fd_write(reg, val) == 0 ? 0 : -11;
}

#endif /* TX32_BENCH_ENABLE */

int k6_main(const k6_api_t *api) {
    if (!api || api->abi != 1u || api->level < 3u) return -3;
#if !TX32_BENCH_ENABLE
    api->say("tx32 inert; enable TX32_BENCH_ENABLE");
    return -9;
#else
    uint16_t saved[N_SAVE];
    uint8_t frame[15];
    uint32_t rcc_save = 0, cr1_save = 0, psc_save = 0, arr_save = 0;
    uint32_t events = 0;
    int keyed = 0, tim_on = 0, ret = 0;
    unsigned i;

    if (api->fd_read(R_CHIP) != 0x4829u) return -6;
    if (api->rx_hz() != TX32_HZ || !safe(api) || (api->fd_read(R_STATE) & 2u)) return -2;
    if ((api->fd_read(R_WORK) & 0xA000u) != 0u) return -8;
    if (KM_RSSI_DBM(api->fd_read(R_RSSI)) > -90) return -7;
    if (wait_us_safe(api, 50000u) != 0) return -4;
    if (KM_RSSI_DBM(api->fd_read(R_RSSI)) > -90) return -7;

    for (i = 0; i < N_SAVE; i++) saved[i] = api->fd_read(SAVE_REGS[i]);

    /* Prepare 15-byte (120-bit = 40 x 3-bit 8-FSK symbols) payload + CRC-16. */
    for (i = 0; i < 13u; i++) frame[i] = PAYLOAD_MSG[i];
    {
        uint16_t crc = crc16_ccitt(frame, 13u);
        frame[13] = (uint8_t)(crc >> 8);
        frame[14] = (uint8_t)(crc & 0xFFu);
    }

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
    if (api->tx_pa(TX32_RF_ENABLE ? 1 : 0) != 0) { ret = -10; goto cleanup; }

    /* Configure continuous wideband DC +1 stream via 64 x 0xFFFF in REG_5F. */
    if ((ret = wr_reg(api, R_SUBAUDIO, 0x0000u)) != 0) goto cleanup;
    if ((ret = wr_reg(api, R_WORK, 0x8000u)) != 0) goto cleanup;
    if ((ret = wr_reg(api, R_IRQ, 0x0000u)) != 0) goto cleanup;
    if ((ret = wr_reg(api, R_PREAMBLE, FSK_MODE_RAW)) != 0) goto cleanup;
    if ((ret = wr_reg(api, R_BAUD, FSK_BAUD_1200)) != 0) goto cleanup;
    if ((ret = wr_reg(api, R_SYNC0, 0xFFFFu)) != 0) goto cleanup;
    if ((ret = wr_reg(api, R_SYNC1, 0xFFFFu)) != 0) goto cleanup;
    if ((ret = wr_reg(api, R_SYNC2, 0x5625u)) != 0) goto cleanup;
    if ((ret = wr_reg(api, R_GAIN, G70(64u))) != 0) goto cleanup;
    /* Clear TX FIFO, settle, write REG_5D after CTRL_BASE, preload 64 x 0xFFFF. */
    if ((ret = wr_reg(api, R_CTRL, CTRL_BASE | CTRL_CLR_TX)) != 0) goto cleanup;
    if ((ret = wr_reg(api, R_CTRL, CTRL_BASE)) != 0) goto cleanup;
    if ((ret = wait_us_safe(api, 2000u)) != 0) goto cleanup;
    if ((ret = wr_reg(api, R_LENGTH, LEN_128B)) != 0) goto cleanup;
    for (i = 0; i < 64u; i++) {
        if ((ret = wr_reg(api, R_FIFO, 0xFFFFu)) != 0) goto cleanup;
    }
    if ((ret = wait_us_safe(api, 10000u)) != 0) goto cleanup;

    /* Start continuous FSK DC stream; wait 25 ms past 20 ms 1B-pre+2B-sync lead. */
    if ((ret = wr_reg(api, R_CTRL, CTRL_BASE | CTRL_TX_EN)) != 0) goto cleanup;
    if ((ret = wait_us_safe(api, 25000u)) != 0) goto cleanup;

    /* B0 (120 ms): sustained DC +1 droop check at REG_70=64. */
    if ((ret = wait_us_safe(api, 120000u)) != 0) goto cleanup;
    events++;

    /* B1 (100 ms): REG_59<9> live TX invert toggle (+1, -1, +1, -1, +1). */
    for (i = 0; i < 5u; i++) {
        uint16_t ctrl = (uint16_t)(CTRL_BASE | CTRL_TX_EN | ((i & 1u) ? CTRL_TX_INV : 0u));
        if ((ret = wr_reg(api, R_CTRL, ctrl)) != 0) goto cleanup;
        events++;
        if ((ret = wait_us_safe(api, 20000u)) != 0) goto cleanup;
    }

    /* B2 (160 ms): Static negative DCS bias (-D) + single-write REG_70[6:0] sweep. */
    if ((ret = wr_reg(api, R_SUBFREQ, DCS_CLK_134)) != 0) goto cleanup;
    if ((ret = wr_reg(api, R_DCSDATA, 0x0FFFu)) != 0) goto cleanup;
    if ((ret = wr_reg(api, R_DCSDATA, 0x87FFu)) != 0) goto cleanup;
    if ((ret = wr_reg(api, R_SUBAUDIO, SUB_NEG_BIAS)) != 0) goto cleanup;
    for (i = 0; i < 8u; i++) {
        if ((ret = wr_reg(api, R_GAIN, G70(B2_LEVELS[i]))) != 0) goto cleanup;
        events++;
        if ((ret = wait_us_safe(api, 20000u)) != 0) goto cleanup;
    }

    /* B3a (224 ms): 8-FSK 16-sym pilot + 40-sym CRC-16 held-out payload @ 250 sym/s. */
    for (i = 0; i < 16u; i++) {
        if ((ret = wr_reg(api, R_GAIN, G70(M8_GAINS[PILOT_SYM[i]]))) != 0) goto cleanup;
        events++;
        if ((ret = wait_us_safe(api, 4000u)) != 0) goto cleanup;
    }
    for (i = 0; i < 40u; i++) {
        unsigned bitpos = i * 3u;
        unsigned byte_idx = bitpos >> 3;
        unsigned bit_off = bitpos & 7u;
        uint16_t two = (uint16_t)(((uint16_t)frame[byte_idx] << 8) |
                                  (byte_idx + 1u < 15u ? (uint16_t)frame[byte_idx + 1u] : 0u));
        uint8_t sym = (uint8_t)((two >> (13u - bit_off)) & 7u);
        if ((ret = wr_reg(api, R_GAIN, G70(M8_GAINS[sym]))) != 0) goto cleanup;
        events++;
        if ((ret = wait_us_safe(api, 4000u)) != 0) goto cleanup;
    }

    /* B3b (64 ms): 32-step linear up-chirp (8 -> 120, 2 ms/step). */
    for (i = 0; i < 32u; i++) {
        uint8_t g = (uint8_t)(8u + ((i * 112u) >> 5));
        if ((ret = wr_reg(api, R_GAIN, G70(g))) != 0) goto cleanup;
        events++;
        if ((ret = wait_us_safe(api, 2000u)) != 0) goto cleanup;
    }

    /* B3c (32 ms): REG_40 global deviation zoom check (scale low byte down). */
    {
        uint16_t orig40 = saved[N_SAVE - 1u];
        uint16_t zoomed = (uint16_t)((orig40 & 0xFF00u) | ((orig40 & 0x00FFu) >> 1));
        if ((ret = wr_reg(api, R_GAIN, G70(120u))) != 0) goto cleanup;
        if ((ret = wr_reg(api, R_DEV, zoomed)) != 0) goto cleanup;
        events++;
        if ((ret = wait_us_safe(api, 32000u)) != 0) goto cleanup;
    }

    ret = (int)events;

cleanup:
    if (keyed) {
        (void)api->fd_write(R_SUBAUDIO, 0x0000u);
        (void)api->fd_write(R_GAIN, 0x0000u);
        (void)api->fd_write(R_CTRL, CTRL_BASE);
        (void)api->fd_write(R_IRQ, 0x0000u);
        (void)api->fd_write(R_DCSDATA, 0x0000u);
        (void)api->fd_write(R_DCSDATA, 0x8000u);
        for (i = 0; i < N_SAVE; i++) (void)api->fd_write(SAVE_REGS[i], saved[i]);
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
        p = put_s(p, "tx32 ok ev=");
        p = put_u32(p, events);
        p = put_s(p, " rf=");
        p = put_u32(p, (uint32_t)TX32_RF_ENABLE);
        *p = 0;
        api->say(buf);
    }
    return ret;
#endif
}
