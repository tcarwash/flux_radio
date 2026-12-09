/* K6 FD6818/B carrier-audio tone-gate detector backend.
 *
 * This is the same existing K6 CW LISTEN detector setup/poll sequence,
 * moved out of the decoder application. It produces a *timed mark/space
 * event*, NOT AF PCM, a 1-bit IF recording, or a calibrated tone level.
 *
 * Porting this exact backing service to a new chip requires physical
 * evidence, or a separate validated algorithm + input service. U2M1/2
 * does not advertise this detector merely because it also has BK4829.
 * SPDX-License-Identifier: MIT
 */
#ifndef FLUX_K6_TONE_BACKEND_H
#define FLUX_K6_TONE_BACKEND_H
#include "k6_mod.h"
#include "../common/flux_tone_gate_hal.h"

static inline int flux_k6_tone_start(const void *ctx,const uint8_t *coef,
                                      uint8_t count,unsigned threshold,
                                      unsigned idle,int speaker) {
    const k6_api_t *api=(const k6_api_t *)ctx;
    if (!api || !api->fd_write || !api->fd_read || !coef ||
        count!=16u || threshold>63u || idle>1u) return -1;
    /* Match CW LISTEN's proven receive-only setup byte for byte.
     * Loader/firmware restore the native receiver mode on exit.
     * Do not assert a capability unless these writes are accepted. */
    for (unsigned i=0;i<16u;i++)
        if(api->fd_write(0x09,(uint16_t)((i<<12)|coef[i]))<0)return -1;
    if(api->fd_write(0x24,(uint16_t)(0x8000u|(threshold<<7)|
                                   (idle<<6)|0x20u|0x0fu))<0)return -1;
    if(api->fd_write(0x3f,0x0800u)<0)return -1;
    if(api->fd_write(0x02,0)<0)return -1;
    if(speaker && api->fd_write(0x47,0x6140u)<0)return -1;
    return 0;
}
/* observation_ms is read from the monotonic host clock BEFORE polling.
 * This is not an ADC timestamp. The MCU I/O makes the edge time uncertain
 * by at least one polling interval; mark this explicitly. */
static inline int flux_k6_tone_poll(const void *ctx,uint32_t observation_ms,
                                    flux_tone_gate_event_t *e) {
    const k6_api_t *api=(const k6_api_t *)ctx;
    if(!api || !e || !api->fd_read || !api->fd_write)return -1;
    const uint16_t b=api->fd_read(0x0b);
    e->monotonic_ms=observation_ms;
    e->keyed=(uint8_t)((b>>12)&1u);
    e->tone_bin=(uint8_t)((b>>8)&15u);
    e->quality_flags=FLUX_TIMED_TIME_UNCERTAIN;
    e->reserved=0;
    if(api->fd_read(0x0c)&1u) {
        if(api->fd_write(0x02,0)<0)return -1;
        (void)api->fd_read(0x02);
    }
    return 0;
}
/* The host restores receiver setup on module completion. This callback
 * is deliberately not a second ad-hoc radio reset in portable code. */
static inline void flux_k6_tone_stop(const void *ctx) {(void)ctx;}
static inline int flux_k6_tone_bind(const k6_api_t *api,flux_tone_gate_hal_t *out) {
    if(!api || !out || api->abi!=1u || api->level<2u ||
       !api->fd_read || !api->fd_write || !api->ms)return 0;
    out->ctx=api;
    out->clock=FLUX_CLOCK_HOST_POLL_MS;
    out->start=flux_k6_tone_start;
    out->poll=flux_k6_tone_poll;
    out->stop=flux_k6_tone_stop;
    return flux_tone_gate_ready(out);
}
#endif
