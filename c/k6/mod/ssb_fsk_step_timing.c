/* One-shot native B-chip FSK held-symbol experiment. Dummy load only.
 * No production registration; host must verify original library and VFO.
 * Uses normal low-power guarded TX, not a raw PA control. Never writes REG08.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
#define HZ 446000000u
#define LEASE 650u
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
 if(!safe(a)||a->tx_pa(1)!=0||cmd(a,0x59,0x08f8))goto cleanup;
 /* Compare the step response at several requested half-period delays.
    The actual rate includes API overhead and is measured from SDR IQ. */
 if(hold(a,100000,1)||wr(a,0x70,0xa0)||hold(a,25000,1))goto cleanup;
 static const uint16_t delays[]={5000,1000,250};
 static const uint8_t counts[]={8,32,80};
 for(unsigned k=0;k<3;k++){
  for(i=0;i<counts[k];i++){
   if((i&3u)==0u&&(!safe(a)||(a->fd_read(0x0c)&1u)))goto cleanup;
   if(a->fd_write(0x70,(i&1u)?0xa0u:0xb0u))goto cleanup;
   a->delay_us(delays[k]);
  }
  if(wr(a,0x70,0xa0)||hold(a,12000,1))goto cleanup;
 }
 result=75;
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
 a->say(result==75?"step timing: 5000,1000,250 us":"held FSK: aborted");
 return result;
}
