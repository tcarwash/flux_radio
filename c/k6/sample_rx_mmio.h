/* FD6818B GP0 RX resource adapter, experimental; no shared-vector mapper.
 * Safe only with host serialization and an authorized receive-IRQ lease.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_SAMPLE_RX_MMIO_H
#define FLUX_SAMPLE_RX_MMIO_H
#include "sample_rx_resources.h"
#include "gp0_rx_stage.h"
#include <stdint.h>
enum {
  RXM_RCC_AHB=0x40021014u, RXM_RCC_APB2=0x40021018u,
  RXM_GPIOB_MODER=0x48000400u, RXM_GPIOB_IDR=0x48000410u,
  RXM_TIM17=0x40014800u,
  RXM_DMA_ISR=0x40020000u, RXM_DMA_IFCR=0x40020004u,
  RXM_DMA_CCR=0x40020008u, RXM_DMA_NDTR=0x4002000cu,
  RXM_DMA_PAR=0x40020010u, RXM_DMA_MAR=0x40020014u,
  RXM_NVIC_ISER=0xe000e100u, RXM_NVIC_ICER=0xe000e180u,
  RXM_NVIC_ISPR=0xe000e200u, RXM_NVIC_ICPR=0xe000e280u
};
enum { RXM_TIM17_EN=1u<<18, RXM_DMA_EN=1u, RXM_IRQ9=1u<<9,
       RXM_DMA_CCR_RUN=(3u<<12)|(1u<<7)|(1u<<5)|0x0fu };
typedef struct {
  int (*read32)(void *ctx,uint32_t addr,uint32_t *out);
  int (*write32)(void *ctx,uint32_t addr,uint32_t value);
  int (*rf_read)(void *ctx,uint8_t reg,uint16_t *out);
  int (*rf_write)(void *ctx,uint8_t reg,uint16_t value);
  /* RX-only state and protected vector claim must be checked by host.
   * claim_vector maps SRAM vectors via the SAME owner as the TX watchdog.
   * It must refuse during PTT or when a different IRQ/vector is in use.
   It installs IRQ9 and its priority, but does not unmask NVIC: this
   adapter unmasks only when the raw ring is configured.
   Return SRX_BUSY with no side effects for a busy vector; return
   SRX_QUARANTINED if a claim could have partially changed mappings.
   Release must be idempotent for a partially installed vector. */
  int (*rx_permitted)(void *ctx);
  int (*claim_vector)(void *ctx,uint32_t handler);
  int (*release_vector)(void *ctx);
} rxm_io;
typedef struct {
  const rxm_io *io;
  void *ctx;
  uint32_t dma_addr,handler,old_ahb,old_apb2;
  uint16_t old_route,old_gate;
  uint8_t vector_claimed;
  uint8_t gp0_changed,gate_changed;
  uint8_t dma_started;
} rxm_host;
/* dma_addr must designate a dedicated, aligned and live 1024-byte buffer.
 * Host must independently validate reserved RAM allocation; no IRQ or
 * module callback may free the buffer until all release steps complete. */
int rxm_init(rxm_host *h,const rxm_io *io,void *ctx,
             uint32_t dma_addr,uint32_t handler);
extern const srx_ops RXM_RESOURCES;
extern const grx_dma_ops RXM_DMA_EVENTS;
#endif
