/* pa11pcm: short receive-only PA11 audio stream for Flux FD6818B research.
   Samples the existing AF output without changing RF registers. No TX/PTT,
   SPI writes, loader changes or resident services. The 0x4819 board results
   are not assumed valid on 0x4829. The output is an indexed hex sample stream
   that the host checks for completeness before exporting WAV.
   Based on pa11adc.h (upstream MIT). SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#include "../k6_mod.h"
#include "pa11adc.h"

#define GPIOA_MODER 0x48000000u
#define GPIOA_OSPEEDR 0x48000008u
#define GPIOA_ODR 0x48000014u
#define GPIOB_ODR 0x48000414u
#define GPIOB_BSRR 0x48000418u
#define GPIOB_BRR 0x48000428u
#define SPK (1u << 2)

/* Default 16-bit, 58-ms capture is unchanged. A separate long
   receive-only module overrides N/W and uses a bounded 8-bit scratch
   buffer, allowing a near-1-second packet without changing firmware. */
#ifndef PA11_PCM_N
#define PA11_PCM_N 1024u
#endif
#ifndef PA11_PCM_W
#define PA11_PCM_W 90u
#endif
#ifndef PA11_PCM_8BIT
#define PA11_PCM_8BIT 0
#endif
#define N PA11_PCM_N
#define W PA11_PCM_W
#define HOLD 3u
#if PA11_PCM_8BIT && PA11_PCM_W != 180u
#error "8-bit PA11 PCM shift is validated only for W=180"
#endif
#ifndef PA11_PCM_DROP
#define PA11_PCM_DROP 4096u
#endif
#define DROP PA11_PCM_DROP
#if PA11_PCM_8BIT
#define PER_LINE 24u
#else
#define PER_LINE 12u
#endif
/* Optional RSSI-owned trigger. API 2 reads only 0x67 and 0x0c; no RF writes.
   Activated by pa11pcm_rf.c, which is distinct from the original sampler. */
#ifndef PA11_PCM_RF_TRIGGER
#define PA11_PCM_RF_TRIGGER 0
#endif
#ifndef PA11_RF_WAIT_MS
#define PA11_RF_WAIT_MS 12000u
#endif
#define PA11_RF_RISE_DB 10u

#ifndef PA11_PCM_MONITOR
#define PA11_PCM_MONITOR 0
#endif
#if PA11_PCM_MONITOR
#include "pa11monitor.h"
#endif


static uint32_t rd(uint32_t a) { return *(volatile uint32_t *)(uintptr_t)a; }
static void wr(uint32_t a, uint32_t v) { *(volatile uint32_t *)(uintptr_t)a = v; }
static char *put(char *p, const char *s) {
  while (*s) *p++ = *s++;
  return p;
}
static char *dec(char *p, uint32_t v) {
  static const uint32_t place[] = {1000000000u,100000000u,10000000u,1000000u,100000u,10000u,1000u,100u,10u,1u};
  int started = 0, i;
  for (i=0;i<10;i++) {
    int d = 0;
    while (v >= place[i]) v -= place[i], d++;
    if (d || started || i == 9) *p++ = (char)('0' + d), started = 1;
  }
  return p;
}
static char *hex4(char *p, uint32_t x) {
  static const char hex[] = "0123456789abcdef";
  *p++ = hex[(x >> 12) & 15u]; *p++ = hex[(x >> 8) & 15u];
  *p++ = hex[(x >> 4) & 15u]; *p++ = hex[x & 15u];
  return p;
}
#if PA11_PCM_8BIT
static char *hex2(char *p, uint32_t x) {
  static const char hex[] = "0123456789abcdef";
  *p++ = hex[(x >> 4) & 15u]; *p++ = hex[x & 15u];
  return p;
}
#endif

int k6_main(const k6_api_t *api) {
  uint32_t moder, ospeed, odr, spk, m_in, room=0, i, j;
  uint32_t t0, t1, lo=0xffffu, hi=0;
#if PA11_PCM_8BIT
  uint8_t *samples;
#else
  uint16_t *samples;
#endif
#if PA11_PCM_MONITOR
  pa11mon_t saved_monitor;
#endif
  pa11_t c={0,0,0,0};
  char line[64], *p;
  int ret=(int)N;
  if (api->abi != 1 || api->level < 2) return -3;
  samples=api->scratch(&room);
#if PA11_PCM_8BIT
  if (!samples || room < N) return -8;
#else
  if (!samples || room < N*2u) return -8;
#endif
#if PA11_PCM_RF_TRIGGER
  {
    uint32_t floor_sum=0, floor, now, begun, rising=0, trigger=0;
    uint16_t rssi=0;
    /* Allow the tuner to settle and establish the *current* quiet
       channel's RF floor. Do not press BCN until armed is printed. */
    for (i=0;i<16;i++) {
      if (api->key_down()) return -2;
      floor_sum+=((api->fd_read(0x67)&0x1ffu)>>1);
      api->delay_us(2500);
    }
    floor=floor_sum>>4;
    p=put(line,"pa11wait armed floor=");p=dec(p,floor);
    p=put(p," rise_db=");p=dec(p,PA11_RF_RISE_DB);
    *p=0;api->say(line);
    begun=api->ms();
    /* Poll about every 2 ms inside the already-loaded module. The host
       cannot miss a packet merely because an upload takes too long. */
    for (;;) {
      now=api->ms();
      if (now-begun>=PA11_RF_WAIT_MS) break;
      if (api->key_down()) {api->say("pa11wait aborted");return -2;}
      rssi=(uint16_t)((api->fd_read(0x67)&0x1ffu)>>1);
      if ((uint32_t)rssi>=floor+PA11_RF_RISE_DB) {
        if (++rising>=2u) {trigger=1;break;}
      } else rising=0;
      api->delay_us(2000);
    }
    if (!trigger) {api->say("pa11wait timeout");return -5;}
    p=put(line,"pa11wait hit rssi=");p=dec(p,rssi);
    p=put(p," sq=");p=hex4(p,api->fd_read(0x0c));
    *p=0;api->say(line);
  }
#endif
  moder=rd(GPIOA_MODER);
  ospeed=rd(GPIOA_OSPEEDR);
  odr=rd(GPIOA_ODR);
  spk=rd(GPIOB_ODR)&SPK;
  m_in=moder & ~(3u << (2 * PA11_PIN));
#if PA11_PCM_MONITOR
  if (pa11mon_open(api,&saved_monitor)<0) {ret=-9;goto done;}
#endif

  p=put(line,"pa11pcm n="); p=dec(p,N);
  p=put(p," w="); p=dec(p,W);
  p=put(p," h="); p=dec(p,HOLD);
  p=put(p," drop="); p=dec(p,DROP);
#if PA11_PCM_8BIT
  p=put(p," q=7");
#endif
  *p=0; api->say(line);
  p=put(line,"pa11pcm r47="); p=hex4(p,api->fd_read(0x47));
  p=put(p," r48="); p=hex4(p,api->fd_read(0x48));
  *p=0; api->say(line);

  wr(GPIOA_OSPEEDR, ospeed | (3u << (2 * PA11_PIN)));
  wr(GPIOB_BRR, SPK);
  (void)pa11_sample(m_in,HOLD,W,&c);
  (void)pa11_sample(m_in,HOLD,W,&c);
  for (i=0;i<DROP;i++) (void)pa11_sample(m_in,HOLD,W,&c);
  t0=api->ticks();
  for (i=0;i<N;i++) {
    uint32_t s;
    if ((i & 63u)==0 && api->key_down()) { ret=-2; goto done; }
    s=pa11_sample(m_in,HOLD,W,&c);
    if (s > W*W) s=W*W;
#if PA11_PCM_8BIT
    /* W=180: raw 0..32400 fits into 0..253 after >>7. */
    s >>= 7;
    samples[i]=(uint8_t)s;
#else
    samples[i]=(uint16_t)s;
#endif
    if (s<lo) lo=s;
    if (s>hi) hi=s;
  }
  t1=api->ticks();
#if PA11_PCM_RF_TRIGGER
  {
    uint32_t r=((api->fd_read(0x67)&0x1ffu)>>1);
    p=put(line,"pa11wait end rssi=");p=dec(p,r);
    p=put(p," sq=");p=hex4(p,api->fd_read(0x0c));
    *p=0;api->say(line);
  }
#endif
done:
  wr(GPIOA_ODR,odr);
  wr(GPIOA_MODER,moder);
  wr(GPIOA_OSPEEDR,ospeed);
#if PA11_PCM_MONITOR
  pa11mon_restore(api,&saved_monitor);
#endif
  if (spk) wr(GPIOB_BSRR,SPK); else wr(GPIOB_BRR,SPK);
  if (ret<0) { api->say("pa11pcm aborted"); return ret; }

  p=put(line,"pa11pcm tick100us="); p=dec(p,(t1-t0)&0xffffu);
  p=put(p," lo="); p=dec(p,lo); p=put(p," hi="); p=dec(p,hi);
  *p=0; api->say(line);
  for (i=0;i<N;i+=PER_LINE) {
#if PA11_PCM_8BIT
    p=put(line,"d8 "); p=hex4(p,i);
    for (j=0;j<PER_LINE && i+j<N;j++) p=hex2(p,samples[i+j]);
#else
    p=put(line,"d "); p=hex4(p,i);
    for (j=0;j<PER_LINE && i+j<N;j++) p=hex4(p,samples[i+j]);
#endif
    *p=0; api->say(line);
    /* At 115200 baud, allow each frame to drain before queuing the next. */
    api->delay_us(8000);
  }
  p=put(line,"pa11pcm end n=");p=dec(p,N);*p=0;
  api->say(line);
  return ret;
}
