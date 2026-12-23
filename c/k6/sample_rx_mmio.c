/* SPDX-License-Identifier: MIT */
#include "sample_rx_mmio.h"
static int rd(rxm_host *h,uint32_t a,uint32_t *v){
 return h->io->read32(h->ctx,a,v)?SRX_IO:SRX_OK;
}
static int wr(rxm_host *h,uint32_t a,uint32_t v){
 return h->io->write32(h->ctx,a,v)?SRX_IO:SRX_OK;
}
int rxm_init(rxm_host *h,const rxm_io *io,void *ctx,
             uint32_t dma_addr,uint32_t handler){
 if(!h||!io||!io->read32||!io->write32||!io->rf_read||!io->rf_write||
    !io->rx_permitted||!io->claim_vector||!io->release_vector||
    (dma_addr&3u)||dma_addr<0x20001028u||
    dma_addr>0x20005bf0u||!(handler&1u))return SRX_INVALID;
 h->io=io;h->ctx=ctx;h->dma_addr=dma_addr;h->handler=handler;
 h->vector_claimed=0;h->gp0_changed=0;h->gate_changed=0;h->dma_started=0;
 return SRX_OK;
}
static int dma_free(rxm_host *h);
static int preflight(rxm_host *h) {
 uint32_t apb,mode,ahb;
 uint16_t gate;
 if(!h->io->rx_permitted(h->ctx))return SRX_BUSY;
 if(rd(h,RXM_RCC_APB2,&apb)||rd(h,RXM_GPIOB_MODER,&mode)||
    rd(h,RXM_RCC_AHB,&ahb))return SRX_IO;
 if((apb&RXM_TIM17_EN)||(mode&(3u<<2)))return SRX_BUSY;
 if(h->io->rf_read(h->ctx,0x33u,&gate))return SRX_IO;
 /* REG33 bit8 = 1 disables GP0 output on both documented K6
  * variants. We will enable GP0 and restore the full old word later.
  * Do not reject normal 0xD300 idle state. */
 /* Active DMA always requires an enabled DMA AHB clock. Detect other
  * channel owners before modifying any clock/register state. */
 return (ahb&RXM_DMA_EN)?dma_free(h):SRX_OK;
}
static int dma_free(rxm_host *h) {
 uint32_t ccr,ndtr,par,mar,isr,nvic,pending;
 /* Called only after the DMA AHB clock is enabled. */
 if(rd(h,RXM_DMA_CCR,&ccr)||rd(h,RXM_DMA_NDTR,&ndtr)||
    rd(h,RXM_DMA_PAR,&par)||rd(h,RXM_DMA_MAR,&mar)||
    rd(h,RXM_DMA_ISR,&isr)||rd(h,RXM_NVIC_ISER,&nvic)||
    rd(h,RXM_NVIC_ISPR,&pending))return SRX_IO;
 return ccr||ndtr||par||mar||(isr&15u)||(nvic&RXM_IRQ9)||
        (pending&RXM_IRQ9)?SRX_BUSY:SRX_OK;
}
static int claim(void *ctx,unsigned res){
 rxm_host *h=(rxm_host*)ctx;
 if(!h||!h->io)return SRX_INVALID;
 uint32_t v;
 if(res==SRX_TIMER)return preflight(h);
 if(res==SRX_CLOCK){
  if(rd(h,RXM_RCC_AHB,&h->old_ahb)||rd(h,RXM_RCC_APB2,&h->old_apb2))
   return SRX_IO;
  /* No partial clock change on write failure: write32 must not report
   * failure after a possible side effect. Model/host must guarantee this. */
  if(wr(h,RXM_RCC_AHB,h->old_ahb|RXM_DMA_EN))return SRX_IO;
  if(wr(h,RXM_RCC_APB2,h->old_apb2|RXM_TIM17_EN))
   return SRX_QUARANTINED;
  int ready=dma_free(h);
  if(ready!=SRX_OK)return SRX_QUARANTINED;
  return SRX_OK;
 }
 if(res==SRX_ROUTE){
  if(h->io->rf_read(h->ctx,0x33u,&h->old_gate)||
     h->io->rf_read(h->ctx,0x34u,&h->old_route))return SRX_IO;
  /* Route write order matches existing physical GP0 module:
   * enable GP0 (REG33[8]=0), then select IF source code 13. */
  h->gate_changed=1;
  if(h->io->rf_write(h->ctx,0x33u,(uint16_t)(h->old_gate&~0x0100u)))
      return SRX_QUARANTINED;
  uint16_t check;
  if(h->io->rf_read(h->ctx,0x33u,&check)||
     check!=(uint16_t)(h->old_gate&~0x0100u))
      return SRX_QUARANTINED;
  h->gp0_changed=1;
  if(h->io->rf_write(h->ctx,0x34u,
        (uint16_t)((h->old_route&0xfff0u)|13u)))return SRX_QUARANTINED;
  if(h->io->rf_read(h->ctx,0x34u,&check)||
     check!=(uint16_t)((h->old_route&0xfff0u)|13u))
      return SRX_QUARANTINED;
  return SRX_OK;
 }
 if(res==SRX_VECTOR){
  int rc=h->io->claim_vector(h->ctx,h->handler);
  if(rc==SRX_BUSY)return SRX_BUSY; /* Must have no side effects. */
  h->vector_claimed=1;
  return rc==SRX_OK?SRX_OK:SRX_QUARANTINED;
 }
 if(res==SRX_DMA){
  /* TIM17 will be a DMA request/cycle counter, not the LED PWM.
   * The physical request pacing issue is unresolved; do not assume
   * sample frequency follows the timer or that IRQ timing is safe. */
  if(rd(h,RXM_DMA_CCR,&v)||v)return SRX_BUSY;
  h->dma_started=1; /* mark before first potentially side-effecting write */
  if(wr(h,RXM_TIM17+0x00u,0)||wr(h,RXM_TIM17+0x28u,0)||
     wr(h,RXM_TIM17+0x2cu,0xffffu)||
     wr(h,RXM_TIM17+0x14u,1)||
     wr(h,RXM_TIM17+0x10u,0)||
     wr(h,RXM_TIM17+0x0cu,1u<<8)||
     wr(h,RXM_TIM17+0x00u,1)||
     wr(h,RXM_DMA_PAR,RXM_GPIOB_IDR)||
     wr(h,RXM_DMA_MAR,h->dma_addr)||
     wr(h,RXM_DMA_NDTR,GRX_RING)||
     wr(h,RXM_DMA_IFCR,15u)||
     wr(h,RXM_NVIC_ICPR,RXM_IRQ9)||
     wr(h,RXM_NVIC_ISER,RXM_IRQ9)||
     wr(h,RXM_DMA_CCR,RXM_DMA_CCR_RUN))return SRX_QUARANTINED;
  if(rd(h,RXM_DMA_CCR,&v)||!(v&1u))return SRX_QUARANTINED;
  return SRX_OK;
 }
 return SRX_INVALID;
}
static int release(void *ctx,unsigned res){
 rxm_host *h=(rxm_host*)ctx;
 if(!h||!h->io)return SRX_INVALID;
 uint32_t v;
 if(res==SRX_DMA){
  /* Disable producer first; on error leave everything leased. */
  if(wr(h,RXM_DMA_CCR,0)||rd(h,RXM_DMA_CCR,&v)||(v&1u))return SRX_IO;
  if(wr(h,RXM_NVIC_ICER,RXM_IRQ9)||rd(h,RXM_NVIC_ISER,&v)||
     (v&RXM_IRQ9)||wr(h,RXM_NVIC_ICPR,RXM_IRQ9))return SRX_IO;
  if(wr(h,RXM_TIM17+0x00u,0)||wr(h,RXM_TIM17+0x0cu,0)||
     wr(h,RXM_DMA_IFCR,15u)||
     wr(h,RXM_DMA_NDTR,0)||wr(h,RXM_DMA_PAR,0)||
     wr(h,RXM_DMA_MAR,0))return SRX_IO;
  h->dma_started=0;
  return SRX_OK;
 }
 if(res==SRX_VECTOR){
  if(h->vector_claimed){
   if(h->io->release_vector(h->ctx))return SRX_IO;
   h->vector_claimed=0;
  }
  return SRX_OK;
 }
 if(res==SRX_ROUTE){
  if(h->gp0_changed){
   if(h->io->rf_write(h->ctx,0x34u,h->old_route))return SRX_IO;
   uint16_t check;
   if(h->io->rf_read(h->ctx,0x34u,&check)||
      check!=h->old_route)return SRX_IO;
   h->gp0_changed=0;
  }
  if(h->gate_changed){
   if(h->io->rf_write(h->ctx,0x33u,h->old_gate))return SRX_IO;
   uint16_t check;
   if(h->io->rf_read(h->ctx,0x33u,&check)||
      check!=h->old_gate)return SRX_IO;
   h->gate_changed=0;
  }
  return SRX_OK;
 }
 if(res==SRX_CLOCK){
  if(rd(h,RXM_DMA_CCR,&v)||(v&1u))return SRX_IO;
  if(wr(h,RXM_RCC_APB2,h->old_apb2)||
     wr(h,RXM_RCC_AHB,h->old_ahb))return SRX_IO;
  return SRX_OK;
 }
 if(res==SRX_TIMER)return SRX_OK;
 return SRX_INVALID;
}
const srx_ops RXM_RESOURCES={claim,release};
static uint32_t dma_flags(void *ctx) {
 rxm_host *h=ctx;uint32_t f=GRX_TE;
 if(rd(h,RXM_DMA_ISR,&f))return GRX_TE;
 return f;
}
static uint32_t dma_remaining(void *ctx) {
 rxm_host *h=ctx;uint32_t n=0;
 if(rd(h,RXM_DMA_NDTR,&n))return 0;
 return n;
}
static void dma_ack(void *ctx,uint32_t f){
 rxm_host *h=ctx;(void)wr(h,RXM_DMA_IFCR,f&(GRX_HT|GRX_TC));
}
const grx_dma_ops RXM_DMA_EVENTS={dma_flags,dma_remaining,dma_ack};
