/* GP0 PGA12 4096-group mailbox probe — short held-PTT, no FSK frames.
 * Uses the already-verified API30 op9 RAW capture and the boot-local
 * MAB1 serial results mailbox. The RFIC TX lease is bounded to 2.4s and
 * does not invoke native FSK or transmit any sample payload.
 * No permanent gain/calibration/firmware changes. 446MHz dummy load.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 30
#define K6_MODULE_OPT z
#include "../k6_mod.h"
#include "sotto_live_engine.h"
#include <stdint.h>
K6_MODULE_NAME("GP0 PGA MTR");

#define GPMAIL_SAMPLES 4096u
#define GPMAIL_HZ 446000000u
#define GPMAIL_PGA 12u
#define STEP_500 23116078u
#define STEP_1000 46232156u
#define STEP_2800 129450037u

typedef char gp_mail_ring_size[(sizeof(sl_pcm_t)==644u)?1:-1];
/* Freestanding ARMv6-M module: no runtime/libgcc dependency. */
__attribute__((noinline,optnone)) void __aeabi_memclr(void *p,unsigned n){
 volatile uint8_t *b=(volatile uint8_t*)p;
 while(n--)*b++=0;
}
static const int8_t s64[64]={
 0,12,25,37,49,60,71,81,90,98,106,112,117,122,125,126,
 127,126,125,122,117,112,106,98,90,81,71,60,49,37,25,12,
 0,-12,-25,-37,-49,-60,-71,-81,-90,-98,-106,-112,-117,-122,-125,-126,
 -127,-126,-125,-122,-117,-112,-106,-98,-90,-81,-71,-60,-49,-37,-25,-12
};

static void put16(uint8_t*p,uint16_t v){p[0]=(uint8_t)v;p[1]=(uint8_t)(v>>8);}
static void put32(uint8_t*p,uint32_t v){
 for(unsigned k=0;k<4;k++)p[k]=(uint8_t)(v>>(8u*k));
}
static uint16_t crc16_xmodem(const uint8_t *d,unsigned n){
 uint16_t c=0;
 for(unsigned i=0;i<n;i++){
  c^=(uint16_t)d[i]<<8;
  for(unsigned j=0;j<8;j++)c=(uint16_t)((c<<1)^((c&0x8000u)?0x1021u:0u));
 }
 return c;
}
static void save_result(const k6_api_t*a,uint8_t d[33]){
 static const char abc[]="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
 uint16_t crc=crc16_xmodem(d,31);
 put16(d+31,crc);
 char msg[50];msg[0]='M';msg[1]='A';msg[2]='B';msg[3]='1';msg[4]=':';
 unsigned k=5;
 for(unsigned i=0;i<33;i+=3){
  uint32_t x=((uint32_t)d[i]<<16)|((uint32_t)d[i+1]<<8)|d[i+2];
  msg[k++]=abc[(x>>18)&63u];msg[k++]=abc[(x>>12)&63u];
  msg[k++]=abc[(x>>6)&63u];msg[k++]=abc[x&63u];
 }
 msg[k]=0;
 a->say(msg);
}
static int ptt_stably_held(const k6_api_t*a){
 uint32_t t=a->ms();
 while(a->ms()-t<9000u){
  int r=a->mic_stream(3,0,0);
  if(r<0||a->key_down())return -4;
  if(r==1){
   unsigned n=0;
   for(;n<12;n++){
    a->delay_us(5000u);
    if(a->mic_stream(3,0,0)!=1||a->key_down())break;
   }
   if(n==12)return 0;
  }else a->delay_us(5000u);
 }
 return -4;
}
static void accumulate(const uint8_t *s,uint8_t report[33]){
 uint32_t phases[3]={0,0,0};
 static const uint32_t steps[3]={STEP_500,STEP_1000,STEP_2800};
 int32_t real[3]={0},imag[3]={0},sum=0;
 uint32_t squares=0;
 unsigned minv=64,maxv=0;
 for(unsigned i=0;i<GPMAIL_SAMPLES;i++){
  uint32_t x=s[i];
  if(x>64u)return;  /* capture is invalid; guarded in caller */
  if(x<minv)minv=x;
  if(x>maxv)maxv=x;
  int32_t dev=(int32_t)x-32;
  sum+=dev;
  squares+=(uint32_t)(dev*dev);
  for(unsigned t=0;t<3;t++){
   unsigned phase=phases[t]>>26;
   real[t]+=dev*(int32_t)s64[(phase+16u)&63u];
   imag[t]+=dev*(int32_t)s64[phase];
   phases[t]+=steps[t];
  }
 }
 put32(report+7,(uint32_t)sum);
 put32(report+11,squares);
 report[15]=(uint8_t)minv;report[16]=(uint8_t)maxv;
 for(unsigned j=0;j<3;j++){
  /* The large signed Q7 I/Q accumulator is divided by 256 before
   * packing. With 4096 samples of 0..64, each signed16 output is
   * within +/-32512. Compute final tone amplitudes on the host. */
  put16(report+17u+4u*j,(uint16_t)(int16_t)(real[j]>>8));
  put16(report+19u+4u*j,(uint16_t)(int16_t)(imag[j]>>8));
 }
}
int k6_main(const k6_api_t*a){
 if(!a||a->abi!=1||a->level<30)return -3;
 if(a->fd_read(0)!=0x4829u||a->rx_hz()!=GPMAIL_HZ)return -10;
 unsigned room=0;
 uint8_t*scratch=a->scratch(&room);
 if(!scratch||((uintptr_t)scratch&3u)||
    room<sizeof(sl_pcm_t)+GPMAIL_SAMPLES)return -8;
 sl_pcm_t*ring=(sl_pcm_t*)scratch;
 uint8_t*samples=scratch+sizeof(*ring);
 a->lcd_text(0,"GP0 PGA METER");
 a->lcd_text(1,"446 DUMMY LOAD");
 a->lcd_text(2,"AIOC: hold PTT");
 a->lcd_flush();
 a->say("MAB1:CLR");
 if(ptt_stably_held(a))return -4;

 uint16_t gain_before=0,gain_after=0,duration=0;
 unsigned lease=0,route=0,capture=0;
 int rc=-1;const char*msg="PGA METER FAIL";
 uint8_t report[33]={0};
 report[0]=12;report[1]=GPMAIL_PGA;
 if(a->tx_on(2400u)){rc=-5;goto done;}
 lease=1;
 if(a->mic_stream(11,0,0)!=0x4750){rc=-29;goto done;}
 gain_before=a->fd_read(0x18);
 if(a->mic_stream(7,0,GPMAIL_PGA)){rc=-6;goto done;}
 route=1;
 if(a->fd_read(0x18)!=(uint16_t)((gain_before&0x07ffu)|(GPMAIL_PGA<<11))){rc=-30;goto done;}
 for(unsigned n=0;n<40;n++){
  a->delay_us(20000u);
  if(a->mic_stream(3,0,0)!=1||a->key_down()){rc=-9;goto done;}
 }
 for(unsigned n=0;n<sizeof(*ring);n++)scratch[n]=0;
 if(a->mic_stream(9,ring,GPMAIL_SAMPLES)){rc=-7;goto done;}
 capture=1;
 uint32_t t=a->ticks(),started=a->ms();
 while(!ring->produced){
  if(ring->lost){rc=-12;goto done;}
  if(a->ms()-started>350u){rc=-13;goto done;}
  if(a->mic_stream(3,0,0)!=1||a->key_down()){rc=-9;goto done;}
  a->delay_us(100u);
 }
 duration=(uint16_t)(a->ticks()-t);
 if(ring->lost||duration<350||duration>1000){rc=-15;goto done;}
 if(a->mic_stream(1,0,0)){rc=-22;goto done;}
 capture=0;route=0;
 gain_after=a->fd_read(0x18);
 if(gain_after!=gain_before){rc=-31;goto done;}
 for(unsigned i=0;i<GPMAIL_SAMPLES;i++){
  if(samples[i]>64u){rc=-18;goto done;}
 }
 report[2]=0x03u; /* 4096 raw samples and exact REG18 restore verified */
 put16(report+3,duration);
 put16(report+5,GPMAIL_SAMPLES);
 put16(report+29,gain_before);
 accumulate(samples,report);
 rc=0;msg="METER SAVED";
done:
 /* Teardown always happens before reporting, even on faults. */
 if(capture||route)a->mic_stream(1,0,0);
 if(lease)a->tx_off();
 if(rc==0)save_result(a,report);
 a->lcd_text(0,msg);
 a->lcd_text(1,(rc==0)?"Serial after EXIT":"PTT / API fault");
 a->lcd_text(2,(rc==0)?"NO FSK data sent":"No data accepted");
 a->lcd_flush();
 return rc?rc:12;
}
