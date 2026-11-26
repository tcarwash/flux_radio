/* SOTTO RX: receive a Sotto-1200 FDV1 burst on the native FD6818B 4800-baud
 * FSK path (API31 fsk4800_rx), decode it with the fixed-point Sotto decoder
 * and play it through the speaker PWM (TIM1_CH4 / DMA1 CH5), as the stock
 * voice-prompt path does. Never transmits. Any key aborts.
 * Returns the superframes played, or: -3 host too old, -4 bad scratch,
 * -5 arm failed, -6 key, -7 fsk4800_rx error, -8 timeout, -9 bad word count,
 * -10/-11/-12 bad FDV1 session/segment/re-arm, -13 burst too long,
 * -14 codebook, -15 TIM1/DMA busy, -16 codebook read fault.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 31
#define K6_MODULE_OPT z
#include "../k6_mod.h"
#include "sotto_m0rt.h"
#include "dv_live_slim_dct.h"
#include "../../fixed/fx_tables.c"
#include "sotto_rx_tabs.h"
#include "sotto_rx_math.inc"
#include "../sotto_dv_wire.c"
#include "sotto_rx_core.h"
K6_MODULE_NAME("SOTTO RX");

/* 64-bit runtime helpers (the Cortex-M0 has none): 32-bit halves only, so
 * the compiler cannot lower these back into themselves. */
typedef unsigned long long rt_u64;
static rt_u64 rt_join(uint32_t lo, uint32_t hi) { return (rt_u64)lo | ((rt_u64)hi << 32); }
rt_u64 __aeabi_lmul(rt_u64 a, rt_u64 b) {
    uint32_t al = (uint32_t)a, ah = (uint32_t)(a >> 32), bl = (uint32_t)b, bh = (uint32_t)(b >> 32);
    uint32_t a0 = al & 0xffffu, a1 = al >> 16, b0 = bl & 0xffffu, b1 = bl >> 16;
    uint32_t p00 = a0 * b0, p01 = a0 * b1, p10 = a1 * b0, p11 = a1 * b1;
    uint32_t lo = p00 + (p01 << 16), c = lo < p00;
    uint32_t t = lo + (p10 << 16);
    c += t < lo;
    return rt_join(t, p11 + (p01 >> 16) + (p10 >> 16) + c + ah * bl + al * bh);
}
rt_u64 __aeabi_llsl(rt_u64 v, int n) {
    uint32_t lo = (uint32_t)v, hi = (uint32_t)(v >> 32);
    if (n <= 0) return v;
    if (n >= 32) return rt_join(0, n >= 64 ? 0 : lo << (n - 32));
    return rt_join(lo << n, (hi << n) | (lo >> (32 - n)));
}
rt_u64 __aeabi_llsr(rt_u64 v, int n) {
    uint32_t lo = (uint32_t)v, hi = (uint32_t)(v >> 32);
    if (n <= 0) return v;
    if (n >= 32) return rt_join(n >= 64 ? 0 : hi >> (n - 32), 0);
    return rt_join((lo >> n) | (hi << (32 - n)), hi >> n);
}
rt_u64 __aeabi_lasr(rt_u64 v, int n) {
    uint32_t lo = (uint32_t)v, hi = (uint32_t)(v >> 32);
    int32_t sh = (int32_t)hi >> 31;
    if (n <= 0) return v;
    if (n >= 32) return rt_join(n >= 64 ? (uint32_t)sh : (uint32_t)((int32_t)hi >> (n - 32)), (uint32_t)sh);
    return rt_join((lo >> n) | (hi << (32 - n)), (uint32_t)((int32_t)hi >> n));
}

#define SOTTO_CB_BASE 0x100000u
#define SOTTO_CB_SIZE 30720u
#define SOTTO_CB_CRC 0xd5856ecdu

#define SEG 80u                 /* 10 ms of audio per ring segment */
#define NSEG 4u

typedef struct {
    rx_core_t core;
    uint16_t ring[NSEG * SEG];
    unsigned cur, last;
} rx_t;

typedef char sotto_rx_scratch_budget_check[(sizeof(rx_t) <= 3008u) ? 1 : -1];

extern void rx_ctx_set(void *);
extern void *rx_ctx_get(void);
__asm__(
  ".syntax unified\n"
  ".thumb\n"
  ".section .text.rx_ctx,\"ax\",%progbits\n"
  ".align 2\n"
  ".global rx_ctx_get\n"
  ".thumb_func\n"
  "rx_ctx_get:\n"
  "adr r0, rx_ctx_word\n"
  "ldr r0, [r0]\n"
  "bx lr\n"
  ".align 2\n"
  ".global rx_ctx_set\n"
  ".thumb_func\n"
  "rx_ctx_set:\n"
  "adr r1, rx_ctx_word\n"
  "str r0, [r1]\n"
  "bx lr\n"
  ".align 2\n"
  "rx_ctx_word:\n"
  ".word 0\n"
  ".previous\n");

static int cb_read(const k6_api_t *a, uint32_t off, void *buf, unsigned n) {
    return a->resource_read(0, off, buf, n);
}

/* FX_CB_SPI: vector i of stage s from the K6CB resource, repacked as the
 * decoder's two-bytes-a-word form (high byte first). */
const int16_t *fx_cb_fetch(int s, int i, int16_t *buf) {
    static const uint16_t base[4] = {0, 512, 1024, 1280};
    rx_core_t *c = (rx_core_t *)rx_ctx_get();
    signed char b[20];
    int j;
    if (s < 0 || s > 3 || i < 0 || i >= (s < 2 ? 512 : 256)) {
        c->fault = 1; s = 0; i = 0;
    }
    if (cb_read((const k6_api_t *)c->api, 32u + ((unsigned)base[s] + (unsigned)i) * 20u, b, 20)) {
        c->fault = 1;
        memset(b, 0, sizeof b);
    }
    for (j = 0; j < FX_CBW; j++) buf[j] = (int16_t)(((unsigned)(uint8_t)b[2 * j] << 8) | (uint8_t)b[2 * j + 1]);
    return buf;
}

static uint32_t crc_step(uint32_t crc, const uint8_t *p, unsigned n) {
    unsigned i, j;
    for (i = 0; i < n; i++) {
        crc ^= p[i];
        for (j = 0; j < 8; j++) crc = (crc >> 1) ^ (0xedb88320u & (0u - (crc & 1u)));
    }
    return crc;
}
static uint32_t le32(const uint8_t *p) {
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}
static int cb_verify(const k6_api_t *a, uint8_t *h) {
    unsigned off;
    uint32_t crc = ~0u;
    if (cb_read(a, 0, h, 32) || h[0] != 'K' || h[1] != '6' || h[2] != 'C' || h[3] != 'B' ||
        h[4] != 1 || h[5] != 0 || h[6] != 20 || h[7] != 0 || le32(h + 8) != SOTTO_CB_SIZE ||
        h[12] != 4 || h[13] != 9 || h[14] != 9 || h[15] != 8 || h[16] != 8 ||
        le32(h + 24) != SOTTO_CB_CRC || ~crc_step(~0u, h, 28) != le32(h + 28))
        return -1;
    for (off = 0; off < SOTTO_CB_SIZE; off += 128u) {
        unsigned k = SOTTO_CB_SIZE - off;
        if (k > 128u) k = 128u;
        if (cb_read(a, 32u + off, h, k)) return -1;
        crc = crc_step(crc, h, k);
    }
    return ~crc == SOTTO_CB_CRC ? 0 : -1;
}

/* ---- speaker: TIM1_CH4 (PA11) PWM fed by DMA1 CH5, as Aura's pwm_audio ---- */
#define RCC_AHBENR 0x40021014u
#define RCC_APB2ENR 0x40021018u
#define GPIOA_MODER 0x48000000u
#define GPIOA_OSPEEDR 0x48000008u
#define GPIOA_AFRH 0x48000024u
#define GPIOB_ODR 0x48000414u
#define GPIOB_BSRR 0x48000418u
#define GPIOB_BRR 0x48000428u
#define SPK (1u << 2)
#define TIM1 0x40012C00u
#define T_CR1 (TIM1 + 0x00)
#define T_DIER (TIM1 + 0x0C)
#define T_SR (TIM1 + 0x10)
#define T_EGR (TIM1 + 0x14)
#define T_CCMR2 (TIM1 + 0x1C)
#define T_CCER (TIM1 + 0x20)
#define T_PSC (TIM1 + 0x28)
#define T_ARR (TIM1 + 0x2C)
#define T_RCR (TIM1 + 0x30)
#define T_CCR4 (TIM1 + 0x40)
#define T_BDTR (TIM1 + 0x44)
#define T_DCR (TIM1 + 0x48)
#define T_DMAR (TIM1 + 0x4C)
#define DMA_IFCR 0x40020004u
#define DMA5_CCR 0x40020058u
#define DMA5_CNDTR 0x4002005Cu
#define DMA5_CPAR 0x40020060u
#define DMA5_CMAR 0x40020064u
#define TOP 2000u
#define MID (TOP / 2)

static uint32_t rd(uint32_t a) { return *(volatile uint32_t *)a; }
static void wr(uint32_t a, uint32_t v) { *(volatile uint32_t *)a = v; }

static void to_pwm(uint16_t *d, const short *pcm, unsigned n) {
    unsigned i;
    for (i = 0; i < n; i++) {
        int v = (int)MID + (pcm[i] >> 5);
        d[i] = (uint16_t)(v < 20 ? 20 : v > 1980 ? 1980 : v);
    }
}

static void tick(rx_t *r) {
    uint32_t pos = NSEG * SEG - (rd(DMA5_CNDTR) & 0xFFFFu);
    unsigned p = 0;
    while (pos >= SEG) pos -= SEG, p++;
    if (p != r->last) {
        r->cur += (p + NSEG - r->last) % NSEG;
        r->last = p;
    }
}

int k6_main(const k6_api_t *a) {
    uint32_t room = 0, timeout, segments = 0, frames = 0, h = 0, l = 0;
    uint8_t next = 0, first = 0, state = 0, *payload, id = 0;
    unsigned n = 0, off = 0, co = 0, k;
    uint16_t *fifo;
    dv_session_ctrl_t c;
    rx_t *r;
    int rr, result = -8;

    if (!a || a->level < 31 || a->abi != 1 || !a->fsk4800_rx || !a->resource_read) return -3;
    r = (rx_t *)a->scratch(&room);
    if (!r || ((uintptr_t)r & 3u) || room < sizeof(*r)) { a->say("SOTTO RX no RAM"); return -4; }
    memset(r, 0, sizeof(*r));
    r->core.api = a;
    rx_ctx_set(&r->core);
    if (cb_verify(a, (uint8_t *)r->ring)) { a->say("SOTTO RX codebook"); return -14; }
    fifo = (uint16_t *)(void *)&r->core.dec.ws;
    payload = (uint8_t *)r->ring;
    a->lcd_text(0, "SOTTO RX");
    a->lcd_text(1, "Listening 4800 FSK");
    a->lcd_text(2, "Any key exits");
    a->lcd_flush();
    if (a->fsk4800_rx(0, 0, 4) != 0) return -5;
    timeout = a->ms() + 4500u;
    for (;;) {
        if ((int32_t)(timeout - a->ms()) <= 0) { result = -8; break; }
        if (a->key_down()) { result = -6; break; }
        rr = a->fsk4800_rx(1, fifo, 0);
        if (rr < 0) { result = -7; break; }
        if (rr == 0) { a->delay_us(500); continue; }
        if (rr != 33) { result = -9; break; }
        timeout = a->ms() + 3000u;
        if (flux_dv_wire_session_rx66((const uint8_t *)fifo, &c, &co)) {
            if (c.kind == DV_SESSION_BEGIN && !state && (c.tag_hi | c.tag_lo)) {
                h = c.tag_hi; l = c.tag_lo; first = c.first_id; next = first; state = 1;
            } else if (c.kind == DV_SESSION_END && state == 1 && c.tag_hi == h && c.tag_lo == l &&
                       segments == c.segments && c.first_id == first &&
                       c.last_id == (uint8_t)(next - 1u) && c.last_frames == frames && segments > 0) {
                state = 2; result = (int)r->core.n; break;
            } else { result = -10; break; }
        } else if (flux_dv_wire_rx66((const uint8_t *)fifo, payload, &id, &n, &off) &&
                   state == 1 && id == next && n >= 1 && n <= 8) {
            if (r->core.n + n > RX_MAX_FRAMES) { result = -13; break; }
            memcpy(r->core.frames[r->core.n], payload, n * SOTTO_BYTES_PER_FRAME);
            r->core.n += n;
            next++; segments++; frames = n;
        } else { result = -11; break; }
        if (a->fsk4800_rx(0, 0, 4) != 0) { result = -12; break; }
    }
    a->fsk4800_rx(2, 0, 0);
    if (result < 0) return result;

    /* ---- Phase 2: Sotto-1200 decode + TIM1_CH4 / DMA1_CH5 PWM playout ---- */
    {
        short *pcm1 = (short *)(void *)r->core.dec.ws.A;
        uint32_t ahb = rd(RCC_AHBENR), apb2 = rd(RCC_APB2ENR), moder = rd(GPIOA_MODER);
        uint32_t ospeed = rd(GPIOA_OSPEEDR), afrh = rd(GPIOA_AFRH), spk = rd(GPIOB_ODR) & SPK;
        uint32_t ccmr2, ccer, bdtr, kk, t0;
        uint16_t r47;
        unsigned total = 2u * (r->core.n + 2u), F = 0, i;
        int ret = (int)r->core.n;

        a->lcd_text(1, "Playing");
        a->lcd_flush();
        rx_core_reset(&r->core);
        r->core.fault = 0;
        for (k = 0; k < 4; k++) {            /* the first two calls (4 halves) are silence */
            if (a->key_down()) return -6;
            rx_half(&r->core, k >> 1, (int)(k & 1u), pcm1, pcm1);
        }
        if (r->core.fault) return -16;
        /* Clock DMA1 and TIM1 before reading their control registers (unclocked DMA reads 0x37). */
        wr(RCC_AHBENR, ahb | 1u);
        wr(RCC_APB2ENR, apb2 | (1u << 11));
        if ((rd(T_CR1) & 1u) || (rd(DMA5_CCR) & 1u)) {
            wr(RCC_APB2ENR, apb2);
            wr(RCC_AHBENR, ahb);
            a->say("SOTTO RX audio busy");
            return -15;
        }
        r47 = a->fd_read(0x47);
        a->fd_write(0x47, (uint16_t)(r47 & ~0x0F00u));
        ccmr2 = rd(T_CCMR2); ccer = rd(T_CCER); bdtr = rd(T_BDTR);
        for (i = 0; i < NSEG * SEG; i++) r->ring[i] = (uint16_t)MID;
        wr(T_CR1, 0); wr(T_DIER, 0); wr(T_PSC, 0); wr(T_ARR, TOP); wr(T_RCR, 5); wr(T_CCR4, MID);
        wr(T_CCMR2, (ccmr2 & ~0xFF00u) | (6u << 12) | (1u << 11));
        wr(T_CCER, 1u << 12);
        wr(T_EGR, 1); wr(T_SR, 0);
        wr(GPIOA_AFRH, (afrh & ~(0xFu << 12)) | (2u << 12));
        wr(GPIOA_OSPEEDR, ospeed | (3u << 22));
        wr(GPIOA_MODER, (moder & ~(3u << 22)) | (2u << 22));
        wr(T_CR1, (1u << 7) | 1u);
        wr(T_BDTR, bdtr | (1u << 15));
        a->delay_us(30000);                    /* the RC filter settles, as stock */
        wr(GPIOB_BSRR, SPK);

        /* Preload the first two audible 20 ms halves (4 segments = 320 samples), then start DMA. */
        for (kk = 4; kk < 6 && kk < total; kk++) {
            short *s0 = (short *)(void *)(r->ring + (F % NSEG) * SEG);
            rx_half(&r->core, kk >> 1, (int)(kk & 1u), s0, pcm1);
            if (r->core.fault) { ret = -16; goto cleanup; }
            to_pwm((uint16_t *)(void *)s0, s0, SEG);
            to_pwm(r->ring + ((F + 1u) % NSEG) * SEG, pcm1, SEG);
            F += 2u;
        }
        F = NSEG;
        r->cur = r->last = 0;
        wr(T_DCR, 0x40u / 4u);
        wr(DMA5_CCR, 0);
        wr(DMA_IFCR, 0xFu << 16);
        wr(DMA5_CPAR, T_DMAR);
        wr(DMA5_CMAR, (uint32_t)(uintptr_t)r->ring);
        wr(DMA5_CNDTR, NSEG * SEG);
        wr(DMA5_CCR, (2u << 12) | (1u << 10) | (1u << 8) | (1u << 7) | (1u << 5) | (1u << 4) | 1u);
        wr(T_DIER, 1u << 8);

        for (kk = 6; kk < total && ret >= 0; kk++) {
            short *s0;
            t0 = a->ms();
            for (;;) {
                tick(r);
                if (F - r->cur <= NSEG - 2u) break;
                if (a->key_down()) { ret = -6; break; }
                if ((a->ms() - t0) > 500u) break;
            }
            if (ret < 0) break;
            s0 = (short *)(void *)(r->ring + (F % NSEG) * SEG);
            rx_half(&r->core, kk >> 1, (int)(kk & 1u), s0, pcm1);
            if (r->core.fault) { ret = -16; break; }
            to_pwm((uint16_t *)(void *)s0, s0, SEG);
            to_pwm(r->ring + ((F + 1u) % NSEG) * SEG, pcm1, SEG);
            F += 2u;
            if (a->key_down()) { ret = -6; break; }
        }
        if (ret >= 0) {
            t0 = a->ms();
            while (F - r->cur > NSEG - 1u && (a->ms() - t0) < 500u) {
                tick(r);
                if (a->key_down()) { ret = -6; break; }
            }
            for (i = 0; i < SEG; i++) r->ring[(F % NSEG) * SEG + i] = (uint16_t)MID;
            F++;
            while (r->cur + 1u < F && (a->ms() - t0) < 500u) {
                tick(r);
                if (a->key_down()) { ret = -6; break; }
            }
        }
cleanup:
        wr(T_DIER, 0);
        wr(DMA5_CCR, 0);
        wr(DMA_IFCR, 0xFu << 16);
        wr(T_CCR4, MID);
        a->delay_us(20000);
        if (!spk) wr(GPIOB_BRR, SPK);
        wr(T_BDTR, bdtr & ~(1u << 15));
        wr(T_CR1, 0);
        wr(T_CCER, ccer);
        wr(T_CCMR2, ccmr2);
        wr(GPIOA_MODER, moder);
        wr(GPIOA_OSPEEDR, ospeed);
        wr(GPIOA_AFRH, afrh);
        wr(RCC_APB2ENR, apb2);
        wr(RCC_AHBENR, ahb);
        a->fd_write(0x47, r47);
        return ret;
    }
}
