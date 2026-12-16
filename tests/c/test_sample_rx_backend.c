/* End-to-end RX backend model using the MMIO mock; no radio access. */
#define main rxm_prior_selftest
#include "test_sample_rx_mmio.c"
#undef main
#include "sample_rx_target_bind.h"
#ifndef GRB_TEST_BOARD
#define GRB_TEST_BOARD FST_K6_FD6818B
#define GRB_TEST_CHIP FST_CHIP_FD6818B
#endif
static unsigned locks,unlocks,halts,masked;
static uint32_t irq_lock(void *ctx){
 (void)ctx;locks++;uint32_t old=masked;masked=1;return old;
}
static void irq_unlock(void *ctx,uint32_t prior){
 (void)ctx;assert(masked);unlocks++;masked=prior;
}
static int irq_halt(void *ctx){
 mock *m=ctx;halts++;m->ccr=0;m->iser&=~RXM_IRQ9;return 0;
}
static const grb_platform PLAT={irq_lock,irq_unlock,irq_halt};
int main(void){
 mock m;init(&m);
 uint32_t raw[256]={0};
 grb_backend backend={0};fsc_capture capture={0};
 fss_config cfg={8000,80,FSS_PCM16,GRP_SOURCE};
 int16_t q[320],scratch[80],out[80];fss_block blk;uint32_t token=0;
 assert(grb_init_target(&backend,&PLAT,&IO,&m,
                         GRB_TEST_BOARD,GRB_TEST_CHIP,1,
                         0x20002000,raw,0x08010001,89000)==0);
 assert(fsc_open(&capture,&GRB_CAPTURE_OPS,&backend,7,&cfg,q,320,4,&token)==0);
 assert(m.rf33==0xd200u&&m.rf34==0x12adu);
 unsigned blocks=0,phase=0,tick=0;
 static const int8_t wave[5]={0,48,30,-30,-48};
#ifdef GRB_TARGET_TEST
 unsigned nhalves=256;
#else
 unsigned nhalves=11125; /* One second at 89 kHz density rate. */
#endif
 for(unsigned half=0;half<nhalves;half++){
   uint8_t *b=(uint8_t*)raw+(half&1u)*512u;
   for(unsigned g=0;g<8;g++){
      unsigned ones=(unsigned)(wave[phase]+64)/2;
      if(++phase==5)phase=0;
      for(unsigned i=0;i<64;i++)b[g*64+i]=(i<ones)?2:0;
   }
   m.isr=(half&1u)?GRX_TC:GRX_HT;
   m.ndtr=(half&1u)?1024:512;
   assert(grb_irq(&backend)==FSS_OK);
   if(++tick==100u||half==nhalves-1u){
      tick=0;
      for(;;){
        int r=fsc_pump(&capture,token,scratch,80);
        if(r==FSS_EMPTY)break;
        assert(r==FSS_OK);
        assert(fss_read(&capture.queue,token,&blk,out,80)==FSS_OK);
        assert(blk.first_frame==blocks*80&&!blk.gap_frames&&!blk.flags);
        blocks++;
      }
   }
 }
#ifdef GRB_TARGET_TEST
 assert(blocks==2);
#else
 assert(blocks==100);
 assert(backend.pcm.sample_next==8000 && backend.pcm.lost_samples==0);
#endif
 assert(locks&&locks==unlocks&&!masked);
 m.rx=0; /* Host PTT requests force a cleanup before any TX. */
 assert(fsc_revoke(&capture,7)==FSS_OK);
 check_clean(&m);
 assert(grb_irq(&backend)==FSS_STALE);
 assert(fsc_open(&capture,&GRB_CAPTURE_OPS,&backend,7,&cfg,q,320,4,&token)==FSS_BUSY);
 m.rx=1;
 assert(fsc_open(&capture,&GRB_CAPTURE_OPS,&backend,8,&cfg,q,320,4,&token)==FSS_OK);
 m.isr=GRX_HT|GRX_TC;m.ndtr=512;
 assert(grb_irq(&backend)==GRX_ORDER&&halts==1);
 assert(m.ccr==0&&!(m.iser&RXM_IRQ9));
 assert(fsc_pump(&capture,token,scratch,80)==GRX_ORDER);
 assert(capture.state==FSC_IDLE);
 check_clean(&m);
 assert(fsc_open(&capture,&GRB_CAPTURE_OPS,&backend,9,&cfg,q,320,4,&token)==FSS_OK);
 m.isr=GRX_TE;m.ndtr=512;
 assert(grb_irq(&backend)==GRX_TRANSFER&&halts==2);
 assert(fsc_pump(&capture,token,scratch,80)==GRX_TRANSFER);
 assert(capture.state==FSC_IDLE);
 check_clean(&m);
 return 0;
}
