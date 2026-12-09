/* SPDX-License-Identifier: MIT */
#include "if_scan.h"
#define REG(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define AHB 0x40021014u
#define APB 0x40021018u
#define DMA 0x40020000u
#define GPIO 0x48000400u
#define TIM17_CLOCK (1u<<18)
#define MIXSTEP 374915u
void k6_if_scan_levels(k6_complex16_t *x,uint8_t *levels){
 unsigned shift=k6_if_fft_scale(x);
 k6_if_fft(x);
 for(unsigned i=0;i<K6_FFT_N;i++){
  uint32_t p=k6_if_power(x[(64u-i)&127u]);
  int v=0;
  if(p){v=24-(int)(2*shift);while(p>1){p>>=1;v++;}}
  levels[i]=(uint8_t)(v<0?0:v);
 }
}
#ifndef K6_SCAN_LEVELS_ONLY
int k6_if_scan_capture(const k6_api_t *api,k6_if_scan_frame_t *frame,unsigned ratio){
 if(!api||!frame||(ratio!=4&&ratio!=8&&ratio!=16&&ratio!=32))return -3;
 if(km_power_switch_off())return -2;
 if(REG(GPIO)&12u)return -4; /* PB1 must be input */
 uint32_t ahb=REG(AHB),apb=REG(APB);
 if(apb&TIM17_CLOCK)return -7; /* never steal another timer owner */
 REG(AHB)=ahb|1;
 if(REG(DMA+8)&1){REG(AHB)=ahb;return -7;}
 uint16_t r33=api->fd_read(0x33),r34=api->fd_read(0x34),r73=api->fd_read(0x73);
 int rc=-9;
 if(api->fd_write(0x33,r33&~0x100u)||api->fd_write(0x34,(r34&0xfff0)|13)||api->fd_write(0x73,r73|0x10))goto done;
 if((api->fd_read(0x34)&15)!=13||!(api->fd_read(0x73)&0x10))goto done;
 api->delay_us(1000);
 REG(APB)=apb|TIM17_CLOCK;
 rc=k6_if_snapshot_capture(&frame->snapshot,ratio,MIXSTEP,&frame->rate);
 /* Do not lend the retired ring to executable code unless DMA is stopped. */
 if(REG(DMA+8)&1u)rc=-7;
 REG(DMA+0xc)=0;REG(DMA+0x10)=0;REG(DMA+0x14)=0;
 REG(APB)=apb;
done:;
 /* Attempt every restoration even if an earlier write failed. Never lend
  * the buffer to a page after a reported RF restoration failure. */
 int restore=api->fd_write(0x73,r73);
 restore|=api->fd_write(0x34,r34);
 restore|=api->fd_write(0x33,r33);
 REG(AHB)=ahb;
 if(!rc && restore)rc=-9;
 return rc;
}
int k6_if_scan_frame(const k6_api_t *api,k6_if_scan_frame_t *frame,unsigned ratio){
 int rc=k6_if_scan_capture(api,frame,ratio);
 if(!rc)k6_if_scan_levels(frame->snapshot.fft,frame->levels);
 return rc;
}
#endif
