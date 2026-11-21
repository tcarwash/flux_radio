/* GP0 slow, RX-only weak-pull pattern for a two-channel bench oscilloscope.
 * Nominal 20 ms levels are observable at a 1 kS/s host trace; this is NOT
 * an RF or calibrated-voltage test. Never sets MCU PB1 to output or TX.
 * Only run while a local operator has electrically verified probe grounds.
 * SPDX-License-Identifier: MIT
 */
#define K6_MODULE_LEVEL 2
#include "../k6_mod.h"
K6_MODULE_NAME("GP0 SCOPE");
#define GPIOB 0x48000400u
#define PUPDR (GPIOB+0x0cu)
#define IDR (GPIOB+0x10u)
#define PULL_MASK (3u<<2)
#define RCC_AHBENR 0x40021014u
#define RCC_APB2ENR 0x40021018u
#define DMA_CCR1 0x40020008u
#define TIM17EN (1u<<18)
#define GP0_OEB 0x0100u
#define COUNT 32u
#ifndef GP0_TEST
static uint32_t rd(uint32_t a) {return *(volatile uint32_t *)(uintptr_t)a;}
static void wr(uint32_t a,uint32_t v) {*(volatile uint32_t *)(uintptr_t)a=v;}
#define POWER_OFF() km_power_switch_off()
#else
extern uint32_t rd(uint32_t a);
extern void wr(uint32_t a,uint32_t v);
extern int power_off(void);
#define POWER_OFF() power_off()
#endif
static int unowned(void) {
  return !(rd(GPIOB)&PULL_MASK) && !(rd(RCC_APB2ENR)&TIM17EN)
      && (!(rd(RCC_AHBENR)&1u) || !(rd(DMA_CCR1)&1u));
}
static int rx(const k6_api_t *a) {
  uint16_t s=a->fd_read(0x30),p=a->fd_read(0x36);
  return (s&0x400fu)==1u && p!=0xffffu && !(p&0x0080u);
}
static int aborting(const k6_api_t *a) {return a->key_down()||POWER_OFF();}
static void report(const k6_api_t *a,const char *tag,unsigned v) {
  char b[48],*p=b;int n;
  while(*tag)*p++=*tag++;
  for(n=12;n>=0;n-=4)*p++="0123456789abcdef"[(v>>n)&15u];
  *p=0;a->say(b);
}
int k6_main(const k6_api_t *a) {
  unsigned i,j,completed=0;
  uint32_t pulls=0;
  uint16_t r33=0,r34=0,r51=0;
  int rc=-5,changed=0,pull_changed=0;
  if(a->level<2 || a->fd_read(0)!=0x4829u)return -3;
  if(!unowned()||!rx(a))return -4;
  if(aborting(a))return -2;
  pulls=rd(PUPDR)&PULL_MASK;
  r33=a->fd_read(0x33);r34=a->fd_read(0x34);r51=a->fd_read(0x51);
  if(pulls || r33!=0x9000u || r34!=0u || r51!=0x9037u)return -4;
  changed=1;
  if(a->fd_write(0x33,(uint16_t)(r33|GP0_OEB)) ||
     a->fd_read(0x33)!=(uint16_t)(r33|GP0_OEB))goto done;
  report(a,"gp0scope begin=",COUNT);
  for(i=0;i<COUNT;++i) {
    unsigned high=i&1u;
    if(aborting(a)) {rc=-2;goto done;}
    if(!unowned()||!rx(a)||a->fd_read(0x33)!=(uint16_t)(r33|GP0_OEB)
       ||a->fd_read(0x34)!=r34||a->fd_read(0x51)!=r51) {rc=-4;goto done;}
    wr(PUPDR,(rd(PUPDR)&~PULL_MASK)|((high?1u:2u)<<2));
    pull_changed=1;
    /* Chunk the dwell for operator abort responsiveness. */
    for(j=0;j<4;++j) {
      a->delay_us(5000u);
      if(aborting(a)) {rc=-2;goto done;}
      if(!unowned()||!rx(a)||a->fd_read(0x33)!=(uint16_t)(r33|GP0_OEB))
        {rc=-4;goto done;}
    }
    if(((rd(IDR)>>1)&1u)!=high || ((a->fd_read(0x0a)&1u)!=high))
      {rc=-6;goto done;}
    ++completed;
  }
  rc=1;
done:
  /* MCU PB1 weak pull must be removed before RFIC GP0 output returns. */
  if(pull_changed)wr(PUPDR,(rd(PUPDR)&~PULL_MASK)|pulls);
  if(changed && (a->fd_write(0x33,r33)||a->fd_read(0x33)!=r33))rc=-7;
  if((rd(PUPDR)&PULL_MASK)!=pulls)rc=-7;
  if(changed && (a->fd_read(0x34)!=r34||a->fd_read(0x51)!=r51))rc=-7;
  report(a,"gp0scope count=",completed);
  report(a,"gp0scope result=",(unsigned)(uint16_t)rc);
  return rc;
}
