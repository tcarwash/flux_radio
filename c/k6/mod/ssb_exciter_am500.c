/* Isolated PA-off 500 Hz amplitude-only measurement on dummy load.
 * Only previously characterized REG36 0x12 and 0x0a; no FSK writes. */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
#define HZ 446000000u
static int valid(const k6_api_t *a) {
 return a->fd_read(0x30)==0xc1fau && !a->key_down() && !km_power_switch_off();
}
static int hold(const k6_api_t *a,unsigned ms) {
 while(ms--) {
  if(!valid(a))return -1;
  a->delay_us(1000u);
 }
 return valid(a)?0:-1;
}
int k6_main(const k6_api_t *a) {
 unsigned i,missed=0;int result=-3;
 if(!a||a->abi!=1||a->level<3||a->rx_hz()!=HZ||
    a->fd_read(0)!=0x4829||a->key_down()||km_power_switch_off()||
    (a->fd_read(0x30)&2u)||KM_RSSI_DBM(a->fd_read(0x67))>=-90)return -1;
 if(a->tx_on(650u))return -2;
 if(a->fd_read(0x19)!=0x1041u||a->fd_read(0x36)!=0xb4a2u)goto done;
 if(hold(a,25)||a->tx_pa(0)||a->fd_read(0x36)!=0x22u||hold(a,140))goto done;
 /* First write uses the full hardware preflight, then host's
    shadowed fast path checks owner/lease/power on every write. */
 if(a->fd_write(0x36,0x22u)||a->fd_read(0x36)!=0x22u){result=-10;goto done;}
 if(a->fd_write(0x36,0x12u)||a->fd_read(0x36)!=0x12u){result=-11;goto done;}
 if(hold(a,3))goto done;
 uint16_t epoch=(uint16_t)a->ticks();
 for(i=0;i<100u;i++) {
  uint16_t due=(uint16_t)(epoch+20u+(i+1u)*10u);
  int16_t delta;unsigned polls=0;
  do {
   delta=(int16_t)((uint16_t)a->ticks()-due);
   if(++polls>10000u){result=-9;goto done;}
   if(delta<0)a->delay_us(20u);
  }while(delta<0);
  if(delta>1){result=-8;goto done;}
  if(delta)missed++;
  if(a->fd_write(0x36,(i&1u)?0x12u:0x0au)){result=-12;goto done;}
 }
 if(hold(a,5))goto done;
 if(missed>10u){result=-8;goto done;}
 result=91;
done:
 (void)a->tx_pa(0);
 a->tx_off();
 a->say(result==91?"PA-off 500Hz amplitude-only succeeded":"PA-off AM500 stopped");
 return result;
}
