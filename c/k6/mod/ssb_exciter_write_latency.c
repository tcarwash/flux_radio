/* One-shot PA-off REG36 guarded callback latency measurement, dummy load only.
 * No raw PA/APC writes, no unbounded repeats, 650ms host TX lease. */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
static int valid(const k6_api_t *a) {
 return !a->key_down()&&!km_power_switch_off()&&a->fd_read(0x30)==0xc1fa;
}
static int hold(const k6_api_t *a,unsigned ms) {
 while(ms--) {if(!valid(a))return -1;a->delay_us(1000);}
 return valid(a)?0:-1;
}
static void hex4(char *s,unsigned v) {
 static const char t[]="0123456789ABCDEF";
 unsigned i;
 for(i=4;i>0;i--) {s[i-1]=t[v&15u];v>>=4;}
}
int k6_main(const k6_api_t *a) {
 static const uint16_t codes[]={
  0x22,0x1a,0x22,0x12,0x22,0x0a,0x22,0x02,
  0x22,0x02,0x22,0x0a,0x22,0x12,0x22,0x1a
 };
 unsigned i,total=0,peak=0,min=0xffffu;int result=-3;
 char msg[]="G36 T=0000 M=0000 m=0000";
 if(!a||a->abi!=1||a->level<3||a->rx_hz()!=446000000u||a->fd_read(0)!=0x4829||
    a->key_down()||km_power_switch_off()||(a->fd_read(0x30)&2u)||
    KM_RSSI_DBM(a->fd_read(0x67))>=-90)return -1;
 if(a->tx_on(650u))return -2;
 if(a->fd_read(0x19)!=0x1041u||a->fd_read(0x36)!=0xb4a2u)goto done;
 if(hold(a,20)||a->tx_pa(0)||a->fd_read(0x36)!=0x22u||hold(a,35))goto done;
 for(i=0;i<sizeof(codes)/sizeof(codes[0]);i++) {
  unsigned t0,t1,dt;
  if(!valid(a))goto done;
  t0=a->ticks();
  if(a->fd_write(0x36,codes[i]))goto done;
  t1=a->ticks();
  dt=t1-t0;total+=dt;if(dt>peak)peak=dt;if(dt<min)min=dt;
  if(a->fd_read(0x36)!=codes[i]||hold(a,2))goto done;
 }
 result=81;
done:
 (void)a->tx_pa(0);a->tx_off();
 if(result==81){
  hex4(msg+6,total);hex4(msg+13,peak);hex4(msg+20,min);
  a->say(msg);
 }else a->say("G36 guarded write test aborted");
 return result;
}
