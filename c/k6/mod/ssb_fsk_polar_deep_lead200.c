/* Unqualified deep-gain 200us compensated PA-off polar test. Dummy load only.
 * Requires isolated reviewed+fast experimental host, NEVER production firmware.
 * No production registration; host must verify original library and VFO.
 * Uses normal low-power guarded TX, not a raw PA control. Never writes REG08.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
#define HZ 446000000u
#define LEASE 650u
#include "ssb_k6_twotone_seq.h"
#include "ssb_k6_polar_amp_deep_seq.h"
static const uint8_t regs[]={0x3f,0x58,0x59,0x5a,0x5b,0x5c,0x5d,0x70,0x72};
static const uint16_t vals[]={0x8000,0x00e1,0x00f8,0xffff,0xffff,0x5625,0x4100,0x0080,0x3065};
static int keyed(const k6_api_t *a){return (a->fd_read(0x30)&2u)!=0;}
static int safe(const k6_api_t *a){return keyed(a)&&!a->key_down()&&!km_power_switch_off();}
static int hold(const k6_api_t *a,unsigned us,int fsk){
 while(us){if(!safe(a)||(fsk&&(a->fd_read(0x0c)&1u)))return -1;
  unsigned n=us>2000u?2000u:us;a->delay_us(n);us-=n;}
 return safe(a)?0:-1;
}
static int wr(const k6_api_t *a,uint8_t r,uint16_t v){
 return !safe(a)||a->fd_write(r,v)||!keyed(a)||a->fd_read(r)!=v;
}
static int cmd(const k6_api_t *a,uint8_t r,uint16_t v){
 return !safe(a)||a->fd_write(r,v)||!keyed(a);
}
int k6_main(const k6_api_t *a){
 uint16_t saved[9]; unsigned i; int result=-4,modified=0,bad=0;
 if(!a||a->abi!=1||a->level<3||a->rx_hz()!=HZ||a->fd_read(0)!=0x4829||
   a->key_down()||km_power_switch_off()||keyed(a)||(a->fd_read(0x3f)&0xa000u)||
   a->fd_read(0x58)||a->fd_read(0x59)||a->fd_read(0x70))return -1;
 if(KM_RSSI_DBM(a->fd_read(0x67))>=-90)return -2;
 a->delay_us(50000);
 if(a->key_down()||km_power_switch_off()||keyed(a)||KM_RSSI_DBM(a->fd_read(0x67))>=-90)return -2;
 if(a->tx_on(LEASE)!=0)return -3;
 /* Native unmodulated reference before changing any FSK settings. */
 if(hold(a,40000,0)||a->tx_pa(0)!=0)goto cleanup;
 if(!safe(a)||a->fd_read(0x36)!=0x0022u)goto cleanup;
 for(i=0;i<9;i++)saved[i]=a->fd_read(regs[i]);
 if((saved[0]&0xa000u)||saved[1]||saved[2]||saved[7])goto cleanup;
 modified=1;
 if(cmd(a,0x02,0))goto cleanup;
 for(i=0;i<9;i++)if(wr(a,regs[i],vals[i]))goto cleanup;
 if(cmd(a,0x59,0x80f8)||wr(a,0x59,0x00f8))goto cleanup;
 for(i=0;i<33;i++)if(cmd(a,0x5f,0xffff))goto cleanup;
 if(a->fd_read(0x0c)&1u)goto cleanup;
 /* Leave PACTL off during FSK sync and all phase steps. */
 if(!safe(a)||a->tx_pa(0)!=0||cmd(a,0x59,0x08f8))goto cleanup;
 /* Prime the held symbol, then start a fixed tick-grid after settling.
    Each deadline is absolute relative to the first slot, never catch up by
    emitting a burst of late writes. Tick counter wraps at 16 bits. */
 if(hold(a,105000,1)||wr(a,0x70,(uint16_t)(0x80u|ss_seq[0]))||hold(a,20000,1))goto cleanup;
 /* This isolated fast-host-only module requires the full physical
    preflight to arm REG36 before starting the 100ms phase tick grid.
    The fast host may use shadowed writes only after that verified write. */
 if(wr(a,0x36,0x22u)){result=-10;goto cleanup;}
 uint16_t last_amp=0x22u;
 uint16_t epoch=(uint16_t)a->ticks();
 unsigned missed=0;
 for(i=0;i<SS_N;i++){
  /* 2ms startup runway: the first gain deadline must not be
     consumed by callbacks following epoch acquisition. */
  uint16_t due=(uint16_t)(epoch+20u+(i+1u)*SS_SLOT_TICKS);
  int16_t delta;
  unsigned polls=0;
  /* REG36 amplitude changes are scheduled two 100us ticks BEFORE the
     phase deadline. The baseline physical IQ showed ~216us lag of
     envelope relative to the desired two-tone beat. The fast callback's
     measured worst periodic spike was 200us, so reserve 200us. */
  if(ss_amp[i]!=last_amp) {
   uint16_t amp_due=(uint16_t)(due-2u);
   do {
    delta=(int16_t)((uint16_t)a->ticks()-amp_due);
    if(++polls>10000u){result=-9;goto cleanup;}
    if(delta<0)a->delay_us(20u);
   }while(delta<0);
   if(delta>1){result=-12;goto cleanup;}
   if(a->fd_write(0x36,(uint16_t)ss_amp[i])){result=-11;goto cleanup;}
   last_amp=ss_amp[i];
  }
  polls=0;
  do {
   delta=(int16_t)((uint16_t)a->ticks()-due);
   if(++polls>10000u){result=-9;goto cleanup;}
   if(delta<0)a->delay_us(20u);
  }while(delta<0);
  if(delta>1){result=-8;goto cleanup;}
  if(delta)missed++;
  /* Write RF phase at the absolute deadline. Periodic operator/FSK
     checks run AFTER phase and gain writes to avoid injecting 125Hz
     start-of-slot timing jitter; host guards still apply per write. */
  if(a->fd_write(0x70,(uint16_t)(0x80u|ss_seq[i])))goto cleanup;
  /* Check at slots 1 modulo 16: the following slot has NO scheduled
     gain change for this fixed 500Hz two-tone quantizer. This prevents
     a slow pair of safety SPI reads consuming the next 200us-early
     amplitude deadline while retaining every-16th safety checks. */
  if((i&15u)==1u&&(!safe(a)||(a->fd_read(0x0c)&1u)))goto cleanup;
 }
 if(hold(a,10000,1))goto cleanup;
 if(missed>SS_N/10u){result=-8;goto cleanup;}
 result=86;
cleanup:
 /* PA OFF first. Never apply TX-era snapshots if the lease is gone. */
 if(a->tx_pa(0)!=0||!keyed(a)){a->tx_off();return -6;}
 if(modified){
  /* Unconditional best effort while keyed, even after operator cancellation. */
  if(a->fd_write(0x59,0x00f8))bad=1;
  if(keyed(a)&&a->fd_write(0x59,0x80f8))bad=1;
  if(keyed(a)&&a->fd_write(0x59,0x00f8))bad=1;
  if(keyed(a)&&a->fd_write(0x3f,0))bad=1;
  if(keyed(a)&&a->fd_write(0x02,0))bad=1;
  for(i=9;i>0;i--){
   if(!keyed(a)){bad=1;break;}
   if(a->fd_write(regs[i-1],saved[i-1])||a->fd_read(regs[i-1])!=saved[i-1])bad=1;
  }
 }
 a->tx_off();
 if(bad)return -5;
 a->say(result==86?"PA-off deep+lead200 2ksps":"held FSK: aborted");
 return result;
}
