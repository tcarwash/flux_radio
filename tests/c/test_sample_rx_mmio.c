/* Host fake MMIO peripheral, no physical radio or privileged operations. */
#include "sample_rx_mmio.h"
#include <stdint.h>
#ifdef RXM_TARGET_TEST
#define assert(x) do { if(!(x)) __builtin_trap(); } while(0)
#else
#include <assert.h>
#endif
typedef struct {
 uint32_t ahb,apb,gpio,ccr,ndtr,par,mar,isr,iser,ispr;
 uint32_t tim[24],failed_addr;
 uint16_t rf33,rf34;
 int rx,vector,vector_busy,dirty_vector,vector_release_fail;
 int write_failure,write_fail_once,rf_fail,fail_nth,writes;
 unsigned vector_claims,vector_releases,flags_acks;
} mock;
static uint32_t *reg(mock *m,uint32_t a){
 if(a==RXM_RCC_AHB)return &m->ahb;
 if(a==RXM_RCC_APB2)return &m->apb;
 if(a==RXM_GPIOB_MODER)return &m->gpio;
 if(a==RXM_DMA_CCR)return &m->ccr;
 if(a==RXM_DMA_NDTR)return &m->ndtr;
 if(a==RXM_DMA_PAR)return &m->par;
 if(a==RXM_DMA_MAR)return &m->mar;
 if(a==RXM_DMA_ISR)return &m->isr;
 if(a==RXM_NVIC_ISER)return &m->iser;
 if(a==RXM_NVIC_ISPR)return &m->ispr;
 if(a>=RXM_TIM17&&a<RXM_TIM17+sizeof(m->tim)&&!((a-RXM_TIM17)&3))
  return &m->tim[(a-RXM_TIM17)/4];
 return 0;
}
static int read32(void *p,uint32_t a,uint32_t *v){
 mock *m=p;uint32_t *ptr=reg(m,a);
 if(!ptr)return -1;
 if(a>=RXM_DMA_ISR&&a<=RXM_DMA_MAR&&!(m->ahb&RXM_DMA_EN))return -1;
 *v=*ptr;return 0;
}
static int write32(void *p,uint32_t a,uint32_t v){
 mock *m=p;uint32_t *ptr=reg(m,a);
 if(!ptr && a!=RXM_DMA_IFCR && a!=RXM_NVIC_ICER &&
    a!=RXM_NVIC_ICPR)return -1;
 if(m->fail_nth&&++m->writes==m->fail_nth){
    m->fail_nth=0;return -1; /* one-shot no-side-effect write failure */
 }
 if(m->write_failure&&(a==m->failed_addr)){
    if(m->write_fail_once)m->write_failure=0;
    return -1; /* no side effect on reported failure */
 }
 if(a==RXM_DMA_IFCR){m->isr&=~v;m->flags_acks+=!!(v&(GRX_HT|GRX_TC));return 0;}
 if(a==RXM_NVIC_ISER){m->iser|=v;return 0;}
 if(a==RXM_NVIC_ICER){m->iser&=~v;return 0;}
 if(a==RXM_NVIC_ICPR){m->ispr&=~v;return 0;}
 *ptr=v;return 0;
}
static int rf_read(void *p,uint8_t reg,uint16_t *v){
 mock *m=p;
 if(m->rf_fail)return -1;
 if(reg==0x33){*v=m->rf33;return 0;}
 if(reg==0x34){*v=m->rf34;return 0;}
 return -1;
}
static int rf_write(void *p,uint8_t reg,uint16_t v){
 mock *m=p;if(m->rf_fail)return -1;
 if(reg==0x33){m->rf33=v;return 0;}
 if(reg==0x34){m->rf34=v;return 0;}
 return -1;
}
static int rx_permitted(void *p){return ((mock*)p)->rx;}
static int claim_vector(void *p,uint32_t handler){
 mock *m=p;assert(handler&1);
 m->vector_claims++;
 if(m->vector_busy)return SRX_BUSY;
 if(m->vector)return SRX_BUSY;
 m->vector=1;
 if(m->dirty_vector)return SRX_QUARANTINED;
 return 0;
}
static int release_vector(void *p){
 mock *m=p;m->vector_releases++;
 if(m->vector_release_fail)return -1;
 m->vector=0;return 0;
}
static const rxm_io IO={read32,write32,rf_read,rf_write,
                      rx_permitted,claim_vector,release_vector};
static void init(mock *m) {
 *m=(mock){0};
 m->ahb=0x00040000u;m->apb=0x00000001u;m->rx=1;m->rf33=0xd300u;m->rf34=0x12a0u;
}
static void check_clean(const mock *m){
 assert(m->ahb==0x00040000u&&m->apb==1);
 assert(m->ccr==0&&m->ndtr==0&&m->par==0&&m->mar==0);
 assert(m->rf34==0x12a0u&&m->rf33==0xd300u&&!m->vector&&!(m->iser&RXM_IRQ9));
}
int main(void){
 mock m;rxm_host h;srx_lease lease={0};
 init(&m);
 assert(rxm_init(&h,&IO,&m,0x20002000u,0x08010001u)==0);
 assert(srx_open(&lease,&RXM_RESOURCES,&h)==0&&lease.held==31);
 assert((m.apb&RXM_TIM17_EN)&&m.vector);
 assert(m.rf33==0xd200u&&m.rf34==0x12adu&&m.par==RXM_GPIOB_IDR&&m.mar==0x20002000u);
 assert(m.ndtr==1024&&m.ccr==RXM_DMA_CCR_RUN);
 assert((m.iser&RXM_IRQ9)!=0);
 m.flags_acks=0;m.isr=GRX_HT;m.ndtr=512;
 assert(RXM_DMA_EVENTS.flags(&h)==GRX_HT);
 assert(RXM_DMA_EVENTS.remaining(&h)==512);
 RXM_DMA_EVENTS.ack(&h,GRX_HT);
 assert(!m.isr&&m.flags_acks==1);
 assert(srx_close(&lease,&RXM_RESOURCES,&h)==0&&!lease.held);
 check_clean(&m);
 m.rx=0;
 assert(srx_open(&lease,&RXM_RESOURCES,&h)==SRX_BUSY&&!lease.held);
 check_clean(&m);
 m.rx=1;m.apb|=RXM_TIM17_EN; /* Inbox LED owns TIM17. */
 assert(srx_open(&lease,&RXM_RESOURCES,&h)==SRX_BUSY&&!lease.held);
 assert((m.apb&RXM_TIM17_EN)&&!m.vector);
 m.apb&=~RXM_TIM17_EN;
 m.gpio|=3u<<2;
 assert(srx_open(&lease,&RXM_RESOURCES,&h)==SRX_BUSY);
 m.gpio=0;m.ccr=1;m.ahb|=RXM_DMA_EN;
 assert(srx_open(&lease,&RXM_RESOURCES,&h)==SRX_BUSY);
 assert(m.ccr==1&&m.ahb&RXM_DMA_EN&&!lease.held);
 m.ccr=0;m.ahb&=~RXM_DMA_EN;
 m.vector_busy=1;
 assert(srx_open(&lease,&RXM_RESOURCES,&h)==SRX_BUSY);
 assert(!m.vector && m.vector_releases==1); /* Prior successful release only */
 check_clean(&m);
 m.vector_busy=0;m.dirty_vector=1;m.vector_release_fail=1;
 assert(srx_open(&lease,&RXM_RESOURCES,&h)==SRX_QUARANTINED);
 assert(m.vector&&lease.fault&&(lease.held&0x0fu)==0x0fu);
 assert(srx_open(&lease,&RXM_RESOURCES,&h)==SRX_BUSY);
 m.vector_release_fail=0;
 assert(srx_close(&lease,&RXM_RESOURCES,&h)==0);
 check_clean(&m);
 m.dirty_vector=0;
 m.failed_addr=RXM_DMA_CCR;m.write_failure=1;m.write_fail_once=0;
 assert(srx_open(&lease,&RXM_RESOURCES,&h)==SRX_QUARANTINED);
 assert(lease.fault&&lease.held==31&&m.vector);
 m.write_failure=0;
 assert(srx_close(&lease,&RXM_RESOURCES,&h)==0);
 check_clean(&m);
 m.failed_addr=RXM_DMA_CCR;m.write_failure=1;m.write_fail_once=1;
 assert(srx_open(&lease,&RXM_RESOURCES,&h)==SRX_IO);
 check_clean(&m);
 assert(rxm_init(&h,&IO,&m,0x20002001u,0x08010001u)==SRX_INVALID);
 assert(rxm_init(&h,&IO,&m,0x20002000u,0x08010000u)==SRX_INVALID);
 /* Inject a failure into each startup write and verify complete rollback.
  * Quarantine must retain memory until cleanup. */
 for(int nth=1;nth<=30;nth++){
   init(&m);lease=(srx_lease){0};
   assert(rxm_init(&h,&IO,&m,0x20002000u,0x08010001u)==0);
   m.fail_nth=nth;
   int result=srx_open(&lease,&RXM_RESOURCES,&h);
   m.fail_nth=0;
   assert(result==SRX_OK||result==SRX_IO||result==SRX_QUARANTINED);
   if(lease.held)assert(srx_close(&lease,&RXM_RESOURCES,&h)==SRX_OK);
   check_clean(&m);
 }
 return 0;
}
