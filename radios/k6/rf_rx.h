/* K6 receive adapter: preserve the existing module ABI and RF call sequence.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_K6_RF_RX_H
#define FLUX_K6_RF_RX_H
#include "../../c/common/flux_rf.h"
#include "../../c/k6/k6_mod.h"

#define FLUX_RF_RX_CAPS (FLUX_RF_CAP_TUNE | FLUX_RF_CAP_BANDWIDTH | FLUX_RF_CAP_RSSI | \
                         FLUX_RF_CAP_FM | FLUX_RF_CAP_AM | FLUX_RF_CAP_DSB | \
                         FLUX_RF_CAP_GAIN | FLUX_RF_CAP_MONITOR | FLUX_RF_CAP_SPEAKER)

typedef k6_api_t flux_rf_t;

static inline __attribute__((always_inline)) void flux_rf_tune_rx(
    const flux_rf_t *rf, uint32_t hz, flux_rf_bandwidth_t bandwidth)
{
    rf->tune(hz, bandwidth == FLUX_RF_WIDE);
}

static inline __attribute__((always_inline)) void flux_rf_wait_us(
    const flux_rf_t *rf, uint32_t us)
{
    rf->delay_us(us);
}

static inline __attribute__((always_inline)) int flux_rf_rssi_dbm(
    const flux_rf_t *rf)
{
    return KM_RSSI_DBM(rf->fd_read(0x67));
}

/* Target-owned snapshot and audio token. Preserve the legacy scratch layout. */
typedef uint16_t flux_rf_audio_t;
typedef struct {
    uint32_t r47, odr, r13, r73, r7e, r3d;
    uint16_t sq[4];
} flux_rf_saved_t;

static const uint16_t flux_k6_gain_regs[] = {
    0x03FFu,
    0x03BEu,
    0x037Eu,
    0x035Eu,
    0x033Eu,
    0x031Eu,
    0x031Cu,
    0x031Au};
static const uint8_t flux_k6_sq_regs[4] = {0x4D, 0x4E, 0x4F, 0x78};

/* GPIO speaker path: the K6 mutes the AF chip before switching the amplifier. */
static inline __attribute__((always_inline)) void flux_k6_speaker(int on)
{
    *(volatile uint32_t *)(uintptr_t)(0x48000400u + (on ? 0x18u : 0x28u)) = 1u << 2;
}

static inline __attribute__((always_inline)) flux_rf_audio_t flux_rf_audio_mode(flux_rf_mode_t mode)
{
    return (uint16_t)(mode == FLUX_RF_AM ? 0x6740u : mode == FLUX_RF_DSB ? 0x6540u : 0x6140u);
}

static inline __attribute__((always_inline)) void flux_rf_audio_route(
    const flux_rf_t *rf, flux_rf_audio_t af, int on)
{
    rf->fd_write(0x47, on ? af : 0x6040u);
    flux_k6_speaker(on);
}

static inline __attribute__((always_inline)) void flux_rf_save(
    const flux_rf_t *rf, flux_rf_saved_t *s)
{
    s->r47 = rf->fd_read(0x47);
    s->r13 = rf->fd_read(0x13);
    s->r73 = rf->fd_read(0x73);
    s->r7e = rf->fd_read(0x7E);
    s->r3d = rf->fd_read(0x3D);
    s->odr = *(volatile uint32_t *)(uintptr_t)0x48000414u & (1u << 2);
}

static inline __attribute__((always_inline)) void flux_rf_demod(
    const flux_rf_t *rf, const flux_rf_saved_t *s, flux_rf_mode_t mode,
    uint8_t *zif, flux_rf_audio_t *af, int audible)
{
    *af = flux_rf_audio_mode(mode);
    if (mode == FLUX_RF_DSB || *zif) {
        *zif = 1;
        rf->fd_write(0x3D, (uint16_t)(mode == FLUX_RF_DSB ? 0 : s->r3d));
    }
    rf->fd_write(0x73, (uint16_t)((s->r73 & ~0x10u) | (mode != FLUX_RF_FM ? 0x10u : 0)));
    if (audible) rf->fd_write(0x47, *af);
}

static inline __attribute__((always_inline)) void flux_rf_monitor(
    const flux_rf_t *rf, flux_rf_saved_t *s, int on)
{
    int k;
    if (on)
        for (k = 0; k < 4; k++) s->sq[k] = rf->fd_read(flux_k6_sq_regs[k]);
    rf->fd_write(0x4D, on ? (uint16_t)((s->sq[0] & 0xFF00u) | 0xFFu) : s->sq[0]);
    rf->fd_write(0x4E, on ? (uint16_t)((s->sq[1] & 0xFF00u) | 0xFFu) : s->sq[1]);
    rf->fd_write(0x4F, on ? 0x7F7Fu : s->sq[2]);
    rf->fd_write(0x78, on ? 0x0000u : s->sq[3]);
}

/* Gain indices are target-specific, 0 restores AGC; caller validates 1..8. */
static inline __attribute__((always_inline)) void flux_rf_gain(
    const flux_rf_t *rf, const flux_rf_saved_t *s, unsigned index)
{
    if (index) {
        rf->fd_write(0x13, flux_k6_gain_regs[index - 1]);
        rf->fd_write(0x7E, (uint16_t)((s->r7e & 0x0FFFu) | 0xB000u));
    } else {
        rf->fd_write(0x13, (uint16_t)s->r13);
        rf->fd_write(0x7E, (uint16_t)s->r7e);
    }
}

static inline __attribute__((always_inline)) void flux_rf_restore(
    const flux_rf_t *rf, const flux_rf_saved_t *s, int zif)
{
    rf->fd_write(0x47, (uint16_t)s->r47);
    rf->fd_write(0x13, (uint16_t)s->r13);
    rf->fd_write(0x73, (uint16_t)s->r73);
    rf->fd_write(0x7E, (uint16_t)s->r7e);
    if (zif) rf->fd_write(0x3D, (uint16_t)s->r3d);
}

static inline __attribute__((always_inline)) void flux_rf_restore_speaker(const flux_rf_saved_t *s)
{
    flux_k6_speaker(s->odr != 0);
}
#endif
