/* FD6818B GP0 receive backend integrating independent resource manager,
 * DMA half reducer and bounded PCM staging. Research-only, not resident.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_SAMPLE_RX_BACKEND_H
#define FLUX_SAMPLE_RX_BACKEND_H
#include "../common/sample_capture.h"
#include "sample_rx_mmio.h"
#include "gp0_rx_pcm.h"
typedef struct {
  /* Must atomically save/disable all interrupts in foreground, returning
   * prior PRIMASK, then restore EXACTLY that value. Must not allocate. */
  uint32_t (*irq_lock)(void *ctx);
  void (*irq_unlock)(void *ctx,uint32_t previous);
  /* IRQ-safe immediate DMA/NVIC quiescence; must never call RFIC, UART,
   * flash, module API or block. Resource lease remains held for teardown. */
  int (*irq_halt)(void *ctx);
} grb_platform;
typedef struct {
  rxm_host mmio;
  srx_lease resources;
  grx_stage reduction;
  grp_pcm pcm;
  const grb_platform *platform;
  void *ctx;
  const volatile uint32_t *raw;
  uint32_t rate;
  int irq_error;
  uint8_t running, quiesced;
} grb_backend;
/* raw is a dedicated, retained 1024-byte aligned DMA buffer at dma_addr.
 * Host enforces pointer/address ownership and RX-only PTT/retune exclusion.
 * No shared vector manager is implemented by this layer. */
int grb_init(grb_backend *b,const grb_platform *platform,
             const rxm_io *io,void *ctx,
             uint32_t dma_addr,const volatile uint32_t *raw,
             uint32_t handler,uint32_t density_rate);
/* Invoked from registered DMA1 CH1 IRQ9 only. */
int grb_irq(grb_backend *b);
/* Bound to generic foreground sample capture service. */
extern const fsc_ops GRB_CAPTURE_OPS;
#endif
