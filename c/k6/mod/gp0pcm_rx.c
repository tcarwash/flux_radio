/* Bounded GP0 digital-IF -> 8-kHz PCM *receive-only* RAM bench.
 * This is an experimental alternative to the near-100%-CPU PA11 GPIO
 * converter. It does NOT implement resident audio or background RX.
 *
 * Uses the previously characterized FD6818B PB1 GP0 code-13 IF and
 * DMA channel 1 + TIM17. Refuses to touch any resource already enabled,
 * refuses REG_33 gating changes, and restores every acquired resource.
 * No TX, retune, flash, PA11 writes, or live serial output while DMA runs.
 * Abort on any possible raw DMA discontinuity; never publish damaged PCM.
 *
 * No physical-radio test has been run on this module. Review before
 * attended RAM-only use; do not flash firmware to test this code.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#include "../k6_mod.h"
#include "gp0pcm_dsp.h"

#define GPIOB_MODER 0x48000400u
#define GPIOB_IDR (GPIOB_MODER+0x10u)
#define RCC_AHBENR 0x40021014u
#define RCC_APB2ENR 0x40021018u
#define TIM17 0x40014800u
#define DMA 0x40020000u
#define DMA_CCR1 (DMA+0x08u)
#define DMA_NDTR1 (DMA+0x0cu)
#define DMA_PAR1 (DMA+0x10u)
#define DMA_MAR1 (DMA+0x14u)
#define TIM17EN (1u<<18)
#define TIM14_CNT 0x40002024u /* independent 100-us Aura uptime timer */
#define RING_SIZE 1024u
#define L 64u
#define PCM_MIN 4096u
#define PCM_LONG 6144u
#define PCM_FS 8000u
#define IF_FS_EST 89000u
#define MAX_STALL_CYCLES 8000u  /* 83 us, < half a raw ring lap */
#define MAX_TOTAL_CYCLES 180000000u /* 1.875 s at nominal 96 MHz */
#define PER_LINE 24u

static uint32_t rd(uint32_t addr) { return *(volatile uint32_t *)(uintptr_t)addr; }
static void wr(uint32_t addr, uint32_t v) { *(volatile uint32_t *)(uintptr_t)addr=v; }
static char *txt(char *p,const char *s) { while(*s) *p++=*s++; return p; }
static char *dec(char *p,uint32_t n) {
  uint32_t v=1000000000u; int started=0;
  while(v) {
    uint32_t d=0;
    while(n>=v) {n-=v;d++;}
    if(d||started||v==1u) { *p++=(char)('0'+d);started=1; }
    v=gp0pcm_udiv(v,10u);
  }
  return p;
}
static char *hex4(char *p,uint32_t x) {
  static const char h[]="0123456789abcdef";
  *p++=h[(x>>12)&15u];*p++=h[(x>>8)&15u];
  *p++=h[(x>>4)&15u];*p++=h[x&15u];
  return p;
}
static char *hex2(char *p,uint32_t x) {
  static const char h[]="0123456789abcdef";
  *p++=h[(x>>4)&15u];*p++=h[x&15u];
  return p;
}
static uint32_t ones(const uint8_t *ring,uint32_t at) {
  const uint32_t *p=(const uint32_t *)(const void *)(ring+at);
  uint32_t i, sum=0;
  for(i=0;i<L/4u;i++) sum+=p[i]&0x02020202u;
  sum>>=1;
  sum=(sum&0x00FF00FFu)+((sum>>8)&0x00FF00FFu);
  return (sum&0xffffu)+(sum>>16);
}
typedef struct {
  uint32_t ahb,apb2,ccr,ndtr,par,mar;
  uint32_t tim_cr1,tim_dier,tim_psc,tim_arr,tim_cnt,tim_sr;
  uint16_t reg34;
} saved_t;

static void stop_dma(void) {
  wr(TIM17+0x00u,0);wr(TIM17+0x0cu,0);
  wr(DMA_CCR1,0);wr(DMA+0x04u,0x0fu);
}
static int restore(const k6_api_t *api,const saved_t *sv,int claimed,int gp0) {
  int result=0;
  if(claimed) {
    stop_dma();
    wr(DMA_NDTR1,sv->ndtr);wr(DMA_PAR1,sv->par);
    wr(DMA_MAR1,sv->mar);wr(DMA_CCR1,sv->ccr);
    wr(TIM17+0x28u,sv->tim_psc);
    wr(TIM17+0x2cu,sv->tim_arr);
    wr(TIM17+0x24u,sv->tim_cnt);
    wr(TIM17+0x10u,sv->tim_sr);
    wr(TIM17+0x0cu,sv->tim_dier);
    wr(TIM17+0x00u,sv->tim_cr1);
  }
  wr(RCC_APB2ENR,sv->apb2);
  if(gp0 && api->fd_write(0x34u,sv->reg34)!=0) result=-13;
  wr(RCC_AHBENR,sv->ahb);
  return result;
}
/* First a bounded, operator-attended RSSI rising edge. No producer
 * resources are owned yet. An already-busy channel is not a trigger. */
static int rf_wait(const k6_api_t *api) {
  uint32_t start,sum=0,now,i,above=0,floor;
  for(i=0;i<16u;i++) {
    if(km_power_switch_off()||api->key_down()) return -2;
    sum+=(api->fd_read(0x67u)&0x1ffu)>>1;
    api->delay_us(2500u);
  }
  floor=sum>>4;
  {
    char line[60],*p=txt(line,"gp0wait armed floor=");
    p=dec(p,floor);*p=0;api->say(line);
  }
  start=api->ms();
  while(api->ms()-start<30000u) {
    if(km_power_switch_off()||api->key_down()) return -2;
    now=(api->fd_read(0x67u)&0x1ffu)>>1;
    if(now>=floor+10u) {
      if(++above>=2u) { api->say("gp0wait hit");return 0; }
    } else above=0;
    api->delay_us(2000u);
  }
  api->say("gp0wait timeout");
  return -5;
}
int k6_main(const k6_api_t *api) {
  saved_t sv;
  gp0pcm_dsp_t dsp;
  uint8_t *ring,*pcm,*scratch;
  uint32_t room,nmax,n=0,producer=0,consumer=0,lastw=0;
  uint32_t prev_tick,prev_coarse,elapsed=0,pending=0,wait_cycles=0,stalls=0;
  uint32_t i,j,w,diff,avail,tick,delta,coarse;
  int claimed=0,gp0=0,ret=0;
  char line[64],*p;
  if(api->abi!=1||api->level<2||km_power_switch_off()) return -3;
  if((rd(GPIOB_MODER)&(3u<<2))!=0) return -4; /* PB1 must be input */
  ret=rf_wait(api);
  if(ret) return ret;
  if(km_power_switch_off()||api->key_down()) return -2;
  scratch=(uint8_t *)api->scratch(&room);
  if(!scratch || ((uintptr_t)scratch&3u) || room<RING_SIZE+PCM_MIN) return -8;
  ring=scratch;pcm=ring+RING_SIZE;
  nmax=room>=RING_SIZE+PCM_LONG?PCM_LONG:PCM_MIN;

  sv.ahb=rd(RCC_AHBENR);sv.apb2=rd(RCC_APB2ENR);
  wr(RCC_AHBENR,sv.ahb|1u); /* DMA registers require its clock */
  if((sv.apb2&TIM17EN)||(rd(DMA_CCR1)&1u)) {
    wr(RCC_AHBENR,sv.ahb);
    api->say("gp0pcm resources busy");
    return -7;
  }
  sv.ccr=rd(DMA_CCR1);sv.ndtr=rd(DMA_NDTR1);
  sv.par=rd(DMA_PAR1);sv.mar=rd(DMA_MAR1);
  sv.reg34=api->fd_read(0x34u);
  /* REG_33[8] cannot safely be changed using the level-2 API.
   * Refuse if it would block the GP0 stream. */
  if(api->fd_read(0x33u)&0x0100u) {
    wr(RCC_AHBENR,sv.ahb);
    api->say("gp0pcm REG33 gated");
    return -5;
  }
  wr(RCC_APB2ENR,sv.apb2|TIM17EN);
  sv.tim_cr1=rd(TIM17+0x00u);sv.tim_dier=rd(TIM17+0x0cu);
  sv.tim_psc=rd(TIM17+0x28u);sv.tim_arr=rd(TIM17+0x2cu);
  sv.tim_cnt=rd(TIM17+0x24u);sv.tim_sr=rd(TIM17+0x10u);
  claimed=1;
  gp0=1; /* restore even when the FD write only partly succeeded */
  if(api->fd_write(0x34u,(uint16_t)((sv.reg34&0xfff0u)|13u))!=0) {
    ret=-6;goto done;
  }
  gp0pcm_init(&dsp,IF_FS_EST);
  wr(DMA_CCR1,0);wr(DMA+0x04u,0x0fu);
  wr(DMA_PAR1,GPIOB_IDR);wr(DMA_MAR1,(uint32_t)(uintptr_t)ring);
  wr(DMA_NDTR1,RING_SIZE);
  wr(TIM17+0x00u,0);wr(TIM17+0x28u,0);
  wr(TIM17+0x2cu,0xffffu);wr(TIM17+0x14u,1);
  wr(TIM17+0x10u,0);wr(TIM17+0x0cu,(1u<<8));
  wr(TIM17+0x00u,1);
  wr(DMA_CCR1,(3u<<12)|(1u<<7)|(1u<<5)|1u);
  prev_tick=rd(TIM17+0x24u)&0xffffu;
  prev_coarse=rd(TIM14_CNT)&0xffffu;
  while(n<nmax) {
    coarse=rd(TIM14_CNT)&0xffffu;
    /* The 96-MHz TIM17 is only 16-bit. A long interruption could
     * alias to a small delta after one or more full counter wraps;
     * independently reject any gap >=200 us in the 100-us clock. */
    if(((coarse-prev_coarse)&0xffffu)>=2u) {stalls++;ret=-10;break;}
    prev_coarse=coarse;
    tick=rd(TIM17+0x24u)&0xffffu;
    delta=(tick-prev_tick)&0xffffu;
    prev_tick=tick;
    elapsed+=delta;pending+=delta;
    if(delta>MAX_STALL_CYCLES) { stalls++;ret=-10;break; }
    if(elapsed>MAX_TOTAL_CYCLES) { ret=-12;break; }
    w=(RING_SIZE-(rd(DMA_NDTR1)&0xffffu))&(RING_SIZE-1u);
    diff=(w-lastw)&(RING_SIZE-1u);
    producer+=diff;lastw=w;
    avail=producer-consumer;
    if(avail>RING_SIZE-L) { stalls++;ret=-10;break; }
    if(avail<L) { wait_cycles+=delta;continue; }
    {
      int emitted=gp0pcm_feed(&dsp,
          (int32_t)(2u*ones(ring,consumer&(RING_SIZE-1u)))-L,
          pending,&pcm[n]);
      consumer+=L;
      pending=0;
      if(emitted) n++;
      if(emitted && (n&63u)==0u) {
      if(km_power_switch_off() ||
         (api->level>=4&&api->key_poll?api->key_poll():api->key_down())) {
        ret=-2;break;
      }
      }
    }
  }
done:
  { int cleanup=restore(api,&sv,claimed,gp0);
    if(cleanup) ret=cleanup; /* never report success if REG_34 restore failed */
  }
  if(ret) {
    p=txt(line,"gp0pcm aborted err=");p=dec(p,(uint32_t)(-ret));
    p=txt(p," n=");p=dec(p,n);
    p=txt(p," stalls=");p=dec(p,stalls);
    *p=0;api->say(line);
    return ret;
  }
  p=txt(line,"gp0pcm n=");p=dec(p,n);
  p=txt(p," fs=8000 lost=0");*p=0;api->say(line);
  p=txt(line,"gp0pcm stats raw=");p=dec(p,consumer);
  p=txt(p," cyc=");p=dec(p,elapsed);
  p=txt(p," wait=");p=dec(p,wait_cycles);*p=0;api->say(line);
  p=txt(line,"gp0pcm ifcross=");p=dec(p,dsp.crossings);
  p=txt(p," bad=");p=dec(p,dsp.bad_periods);*p=0;api->say(line);
  for(i=0;i<n;i+=PER_LINE) {
    p=txt(line,"d8 ");p=hex4(p,i);
    for(j=0;j<PER_LINE&&i+j<n;j++) p=hex2(p,pcm[i+j]);
    *p=0;api->say(line);
    api->delay_us(8000u);
  }
  p=txt(line,"gp0pcm end n=");p=dec(p,n);*p=0;api->say(line);
  return (int)n;
}
