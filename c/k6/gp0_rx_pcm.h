/* GP0 FM discriminator and bounded interrupt-to-foreground PCM handoff.
 * Internal RX-only research component. No MMIO or TX calls. SPDX-License-Identifier: MIT */
#ifndef FLUX_GP0_RX_PCM_H
#define FLUX_GP0_RX_PCM_H
#include "gp0_rx_stage.h"
#include "../common/sample_service.h"
enum { GRP_SLOTS=2, GRP_RATE=8000, GRP_SOURCE=1 };
typedef struct {
    uint32_t fs, phase, density_next, last_cross, last_valid;
    uint32_t sample_next, lost_samples, crossings, bad_periods;
    int32_t prev, smooth_hz, dc_hz;
    uint8_t have_cross, have_dc;
    uint8_t frames, fill, dropping, read, count;
    int fault;
    uint32_t first[GRP_SLOTS];
    int16_t pcm[GRP_SLOTS][FSS_MAX_FRAMES];
} grp_pcm;
/* init only while the IRQ is stopped; density_rate is a measured estimate. */
int grp_init(grp_pcm *s,uint32_t density_rate,uint8_t block_frames);
/* ISR only. Accept precisely one validated contiguous half. Faults latch.
 * DMA errors must call grp_fault and stop hardware, never invent gap lengths. */
int grp_push(grp_pcm *s,const grx_half *half);
void grp_fault(grp_pcm *s,int reason);
/* Foreground only, producer IRQ masked with compiler/memory barrier.
 * Copies one complete block, never exposes DMA/IRQ-owned memory.
 * A failed read must not make a partial block visible. */
int grp_take(grp_pcm *s,uint32_t *first,int16_t *out,uint16_t frames);
#endif
