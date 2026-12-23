/* SPDX-License-Identifier: MIT */
#include "sample_rx_backend.h"
int grb_init(grb_backend *b,const grb_platform *platform,
             const rxm_io *io,void *ctx,
             uint32_t dma_addr,const volatile uint32_t *raw,
             uint32_t handler,uint32_t density_rate) {
  if(!b||!platform||!platform->irq_lock||!platform->irq_unlock||
     !platform->irq_halt||!raw||((uintptr_t)raw&3u)||
     density_rate<80000||density_rate>96000)return FSS_INVALID;
  int r=rxm_init(&b->mmio,io,ctx,dma_addr,handler);
  if(r)return FSS_INVALID;
  b->platform=platform;b->ctx=ctx;b->raw=raw;b->rate=density_rate;
  b->resources=(srx_lease){0};b->reduction=(grx_stage){0};
  b->running=0;b->quiesced=1;b->irq_error=0;
  return FSS_OK;
}
static int open_backend(void *ctx,const fss_config *cfg){
  grb_backend *b=ctx;
  if(!b||!cfg||b->running||b->resources.held)return FSS_BUSY;
  if(cfg->format!=FSS_PCM16||cfg->source!=GRP_SOURCE||
     cfg->rate_hz!=GRP_RATE||!cfg->frames||cfg->frames>FSS_MAX_FRAMES)
      return FSS_UNAVAILABLE;
  if(grp_init(&b->pcm,b->rate,(uint8_t)cfg->frames))return FSS_INVALID;
  b->reduction=(grx_stage){0};b->irq_error=0;b->quiesced=1;
  int r=srx_open(&b->resources,&RXM_RESOURCES,&b->mmio);
  if(r){
    if(b->resources.held)return FSC_QUARANTINED;
    return r==SRX_BUSY?FSS_BUSY:FSC_IO;
  }
  b->quiesced=0;b->running=1;
  return FSS_OK;
}
int grb_irq(grb_backend *b){
  if(!b||!b->running)return FSS_STALE;
  grx_half half;
  int r=grx_reduce(&b->reduction,&RXM_DMA_EVENTS,&b->mmio,b->raw,&half);
  if(r==GRX_EMPTY)return FSS_EMPTY;
  if(r==GRX_OK)r=grp_push(&b->pcm,&half);
  if(r==GRX_OK)return FSS_OK;
  b->irq_error=r;
  grp_fault(&b->pcm,r);
  b->running=0;
  if(b->platform->irq_halt(b->ctx)==0)b->quiesced=1;
  return r;
}
static int poll_backend(void *ctx,uint32_t *first,int16_t *out,uint16_t frames){
  grb_backend *b=ctx;
  if(!b)return FSS_INVALID;
  uint32_t prior=b->platform->irq_lock(b->ctx);
  int r;
  if(b->irq_error)r=b->irq_error;
  else r=grp_take(&b->pcm,first,out,frames);
  b->platform->irq_unlock(b->ctx,prior);
  return r;
}
static int close_backend(void *ctx){
  grb_backend *b=ctx;
  if(!b)return FSS_INVALID;
  uint32_t prior=b->platform->irq_lock(b->ctx);
  int r=srx_close(&b->resources,&RXM_RESOURCES,&b->mmio);
  if(r==SRX_OK){b->quiesced=1;b->running=0;b->irq_error=0;}
  b->platform->irq_unlock(b->ctx,prior);
  return r==SRX_OK?FSS_OK:FSC_QUARANTINED;
}
const fsc_ops GRB_CAPTURE_OPS={open_backend,poll_backend,close_backend};
