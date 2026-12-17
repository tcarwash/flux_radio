/* One shot: separately time first slow preflight plus 32 cached gain writes.
 * The 16th and 32nd fast writes trigger host REG36 verification readback.
 * Dummy-load-only isolated fast SSB lab. PA control stays OFF throughout. */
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
 unsigned i;for(i=4;i>0;i--){s[i-1]=t[v&15u];v>>=4;}
}
int k6_main(const k6_api_t *a) {
 int result=-3;unsigned i,total=0,peak=0,min=0xffffu,arm=0,r16=0,r32=0;
 char msg[]="G36 A=0000 T=0000 M=0000 m=0000 R=0000 Q=0000";
 if(!a||a->abi!=1||a->level<3||a->rx_hz()!=446000000u||a->fd_read(0)!=0x4829||
    a->key_down()||km_power_switch_off()||(a->fd_read(0x30)&2u)||
    KM_RSSI_DBM(a->fd_read(0x67))>=-90)return -1;
 if(a->tx_on(650u))return -2;
 if(a->fd_read(0x19)!=0x1041u||a->fd_read(0x36)!=0xb4a2u)goto done;
 if(hold(a,20)||a->tx_pa(0)||a->fd_read(0x36)!=0x22u||hold(a,35))goto done;
 {
  unsigned t0=a->ticks();
  if(!valid(a)||a->fd_write(0x36,0x22u))goto done;
  arm=a->ticks()-t0;
  if(a->fd_read(0x36)!=0x22u)goto done;
 }
 for(i=0;i<32u;i++) {
  uint16_t code=(i&1u)?0x22u:0x12u;
  unsigned t0,t1,dt;
  if(!valid(a))goto done;
  t0=a->ticks();
  if(a->fd_write(0x36,code))goto done;
  t1=a->ticks();
  dt=t1-t0;
  total+=dt;if(dt>peak)peak=dt;if(dt<min)min=dt;
  if(i==15u)r16=dt;if(i==31u)r32=dt;
  if(a->fd_read(0x36)!=code||hold(a,2))goto done;
 }
 result=83;
done:
 (void)a->tx_pa(0);a->tx_off();
 if(result==83){
  hex4(msg+6,arm);hex4(msg+13,total);hex4(msg+20,peak);
  hex4(msg+27,min);hex4(msg+34,r16);hex4(msg+41,r32);
  a->say(msg);
 }else a->say("G36 cached periodic timing aborted");
 return result;
}
