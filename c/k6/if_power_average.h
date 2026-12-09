/* Scan spectrum power integration. No floating point, division or heap.
 * Input FFT bins are block-scaled by k6_if_fft_scale; undo that gain
 * before averaging in a common Q8 linear-power domain. SPDX-License-Identifier: MIT */
#ifndef K6_IF_POWER_AVERAGE_H
#define K6_IF_POWER_AVERAGE_H
#include "if_scan.h"
#define K6_IF_Q8_POWER_CAP 0x0fffffffu
static inline unsigned k6_if_log2u(uint32_t p){
 unsigned n=0;while(p>1){p>>=1;n++;}return n;
}
static inline uint32_t k6_if_bin_power(k6_complex16_t x){
 return (uint32_t)((int32_t)x.i*x.i)+(uint32_t)((int32_t)x.q*x.q);
}
static inline int k6_if_frame_exponent(const k6_if_scan_frame_t *f){
 /* Recover the exact even gain exponent from an unclamped nonzero bin.
  * API32 preserves the scaled FFT and its integer log power. */
 for(unsigned i=0;i<128;i++){
  uint32_t p=k6_if_bin_power(f->snapshot.fft[(64u-i)&127u]);
  if(!p||!f->levels[i])continue;
  int e=24+(int)k6_if_log2u(p)-(int)f->levels[i];
  if(e>=0&&e<=24&&!(e&1))return e;
 }
 return -1;
}
static inline uint32_t k6_if_power_q8(uint32_t p,unsigned exponent){
 if(exponent>=8){
  p>>=exponent-8;
  return p>K6_IF_Q8_POWER_CAP?K6_IF_Q8_POWER_CAP:p;
 }
 unsigned s=8-exponent;
 return p>(K6_IF_Q8_POWER_CAP>>s)?K6_IF_Q8_POWER_CAP:p<<s;
}
static inline unsigned k6_if_q8_level(uint32_t p){
 return p?16u+k6_if_log2u(p):0u;
}
static inline uint32_t k6_if_power_ema(uint32_t prev,uint32_t now){
 /* 1/4 update, bounded so 3*prev + now cannot overflow. */
 return (3u*prev+now+2u)>>2;
}
#endif
