/* SPDX-License-Identifier: MIT */
#include "k6_mod.h"
#include "if_snapshot.h"
#include "if_iq.h"
#include "if_cic.h"
#define REG(a) (*(volatile uint32_t *)(a))
#define TIM 0x40014800u
#define DMA 0x40020000u
#define GPIO 0x48000400u
#define RING K6_IF_SNAPSHOT_RING
static uint32_t divu(uint32_t n,uint32_t d){
 uint32_t q=0,b=1;if(!d)return 0;
 while(d<n&&!(d&0x80000000u))d<<=1,b<<=1;
 while(b){if(n>=d)n-=d,q|=b;d>>=1;b>>=1;}return q;
}
static unsigned count64(const volatile uint32_t *q){
 uint32_t a=0,m=0x02020202u;
 for(unsigned j=0;j<16;j+=4)a+=(q[j]&m)+(q[j+1]&m)+(q[j+2]&m)+(q[j+3]&m);
 a>>=1;a=(a&0xff00ffu)+((a>>8)&0xff00ffu);return (a&65535)+(a>>16);
}
static void snapshot_stop(void){REG(TIM)=0;REG(TIM+12)=0;REG(DMA+8)=0;REG(DMA+4)=15;}
/* Snapshot, measured clock. No display or serial operations while DMA runs.
 * Reject every block with a suspected missing lap or DMA error. */
int k6_if_snapshot_capture(k6_if_snapshot_t *s,unsigned ratio,uint32_t step,uint32_t *rate){
 if(!s||!rate||!ratio||ratio>32||(ratio&(ratio-1)))return -3;
 k6_if_iq_t mix;k6_if_cic_t cic;
 k6_if_iq_init(&mix,0,1);k6_if_cic_init(&cic,(uint16_t)ratio);
 REG(TIM)=0;REG(TIM+0x28)=0;REG(TIM+0x2c)=65535;REG(TIM+0x30)=0;
 REG(TIM+0x14)=1;REG(TIM+0x10)=0;REG(TIM+0xc)=1u<<8;
 REG(DMA+8)=0;REG(DMA+4)=15;REG(DMA+0x10)=GPIO+0x10;
 REG(DMA+0x14)=(uint32_t)s->ring;REG(DMA+0xc)=RING;
 REG(TIM)=1;
 uint32_t last=REG(TIM+0x24)&65535,t=0,lp=0,w0=0,used=0,n=0,cpb=4320,rt=0,rp=0;
 unsigned warm=8;
 REG(DMA+8)=(3u<<12)|(1u<<7)|(1u<<5)|1;
 while(n<128){
   if(km_power_switch_off()){snapshot_stop();return -2;}
   uint32_t now=REG(TIM+0x24)&65535,dt=(now-last)&65535;
   last=now;t+=dt;
   uint32_t w=RING-(REG(DMA+0xc)&65535);
   if(w<w0)lp+=RING;w0=w;
   uint32_t p=lp+w,lag=p-used;
   if(dt>RING*12u||lag>RING-64||(REG(DMA)&8)||t>9600000u){snapshot_stop();return -1;}
   if(t-rt>=240000u&&p>rp){cpb=divu((t-rt)<<8,p-rp);rt=t;rp=p;}
   if(lag<64)continue;
   int x=(int)count64(s->ring+((used&(RING-1))>>2))-32;
   used+=64;
   uint32_t stamp=t-(((p-used+32)*cpb)>>8);
   int16_t i,q,oi,oq;mix.phase=stamp*step;
   k6_if_iq_push(&mix,(int16_t)(x*32),&i,&q);
   if(!k6_if_cic_push(&cic,i,q,&oi,&oq))continue;
   if(warm){warm--;continue;}
   s->fft[n++]=(k6_complex16_t){oi,oq};
 }
 snapshot_stop();
 *rate=divu(384000000u,cpb*ratio); /* 96MHz * 256 / 64 */
 return 0;
}

#undef RING
#undef GPIO
#undef DMA
#undef TIM
#undef REG
