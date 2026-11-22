/* GP0 IF -> FM audio, experimental fixed-point producer.
 * Feed the signed result of each 64-byte PB1 DMA density count at
 * ~85-92 kHz, together with the elapsed 96-MHz timer cycles.
 * No GPIO or peripheral accesses: host-testable and receive-only.
 * The input-rate estimate is calibrated only approximately; DC tracking
 * removes its fixed frequency bias. Not an audio fidelity specification.
 * SPDX-License-Identifier: MIT */
#ifndef K6_GP0PCM_DSP_H
#define K6_GP0PCM_DSP_H
#include <stdint.h>
/* ARM Cortex-M0 has no integer divide instruction and RAM modules do not
 * link compiler-rt. Bounded software long division, no external symbols. */
static uint32_t gp0pcm_udiv(uint32_t n,uint32_t d) {
  uint32_t q=0,bit=1;
  if(!d) return 0;
  while(d<=0x3fffffffu && (d<<1)<=n) {d<<=1;bit<<=1;}
  while(bit) {
    if(n>=d) {n-=d;q|=bit;}
    d>>=1;bit>>=1;
  }
  return q;
}
typedef struct {
  int32_t prev, smooth_hz, dc_hz;
  uint32_t n, last_cross_q8, have_cross, have_dc;
  uint32_t out_hz, cycles, next_pcm_cycle;
  uint32_t crossings, pcm_samples, bad_periods;
} gp0pcm_dsp_t;

static void gp0pcm_init(gp0pcm_dsp_t *d, uint32_t in_hz) {
  uint32_t i;
  uint32_t *p=(uint32_t *)d;
  for(i=0;i<sizeof(*d)/4;i++) p[i]=0;
  d->out_hz=in_hz;
  d->next_pcm_cycle=12000u; /* 96 MHz / 8000 output PCM samples/s */
}
/* One input; at most one output byte per call (normally every ~11 calls).
   Output 0..255 with 128 at FM discriminator center. */
static int gp0pcm_feed(gp0pcm_dsp_t *d, int32_t x,
                       uint32_t tick_delta, uint8_t *pcm) {
  d->cycles+=tick_delta;
  if(d->prev<0 && x>=0) {
    uint32_t t=((d->n-1u)<<8) +
      gp0pcm_udiv((uint32_t)(-d->prev)*256u,(uint32_t)(x-d->prev));
    if(d->have_cross) {
      uint32_t period=t-d->last_cross_q8;
      if(period>=900u && period<=2200u) {
        int32_t hz=(int32_t)gp0pcm_udiv(d->out_hz*256u+period/2u,period);
        if(!d->have_dc) {
          d->dc_hz=d->smooth_hz=hz;
          d->have_dc=1;
        } else {
          d->smooth_hz+=(hz-d->smooth_hz)/2;
          d->dc_hz+=(d->smooth_hz-d->dc_hz)/2048;
        }
        d->crossings++;
      } else d->bad_periods++;
    }
    d->last_cross_q8=t;
    d->have_cross=1;
  }
  d->prev=x;
  d->n++;
  if(d->cycles>=d->next_pcm_cycle) {
    int32_t amplitude=128;
    if(d->have_dc) {
      int32_t err=d->smooth_hz-d->dc_hz;
      amplitude+=err>=0?(int32_t)gp0pcm_udiv((uint32_t)err,50u)
                       :-(int32_t)gp0pcm_udiv((uint32_t)(-err),50u);
    }
    if(amplitude<0) amplitude=0;
    if(amplitude>255) amplitude=255;
    *pcm=(uint8_t)amplitude;
    d->pcm_samples++;
    d->next_pcm_cycle+=12000u;
    return 1;
  }
  return 0;
}
#endif
