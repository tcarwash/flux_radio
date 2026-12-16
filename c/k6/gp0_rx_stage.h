/* Receive-only GP0 DMA half reduction. No MMIO, RF, timer or vector changes.
 * IRQ caller owns DMA, acknowledges only the observed channel-1 flag,
 * and must disable the producer on any fault. SPDX-License-Identifier: MIT */
#ifndef FLUX_GP0_RX_STAGE_H
#define FLUX_GP0_RX_STAGE_H
#include <stdint.h>
enum { GRX_RING=1024, GRX_HALF=512, GRX_GROUP=64, GRX_DENSITIES=8 };
enum { GRX_HT=4, GRX_TC=2, GRX_TE=8 };
enum { GRX_OK=0, GRX_EMPTY=1, GRX_FAULT=-1, GRX_ORDER=-2,
       GRX_OVERWRITE=-3, GRX_TRANSFER=-4, GRX_LIMIT=-5 };
typedef struct {
    uint32_t half_index;
    uint32_t fault_count;
    int fault;
    uint8_t expect_tc;
} grx_stage;
typedef struct {
    uint32_t first_density;
    int8_t density[GRX_DENSITIES];
} grx_half;
/* reads must observe live volatile DMA ISR and NDTR. The IRQ must be exclusive,
 * non-reentrant, and no other code may clear flags. ack must clear just
 * the passed HT/TC flag, never the channel-wide global flag. */
typedef struct {
    uint32_t (*flags)(void *ctx);
    uint32_t (*remaining)(void *ctx);
    void (*ack)(void *ctx,uint32_t flag);
} grx_dma_ops;
int grx_reduce(grx_stage *s,const grx_dma_ops *ops,void *ctx,
               const volatile uint32_t raw[GRX_RING/4],grx_half *out);
#endif
